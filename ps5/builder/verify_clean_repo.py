#!/usr/bin/env python3
"""Technical audit of ps5/builder files and packages before publishing a repository or release.

Recursively checks directories, loose files, archives (.zip, .tar, .tar.gz, .tgz, .tar.zst, .AppImage, .dmg) and
final self-extracting packages (.exe with a PWBLDR01 trailer) to detect:
1. Symbols of functions lifted from the game (`f_700*`, `f_710*`, `guest_main_`, etc.) in `.o` objects and `.a` archives
   (all of their members included), using a mandatory `llvm-nm`.
2. Forbidden byte sequences (`FORBIDDEN_BYTES`: the `build_id` of `exefs/main` 1.8.0 and 1.0.0) anywhere in the
   contents of each file (read in overlapping chunks).
3. Generated C code/headers (`main_*.c`, `sdk_*.c`, `subsdk0_*.c`, `subsdk1_*.c`, `layout.h`, `layout.json`,
   `patches.h` or `f_7[0-9a-f]{9}(` definitions) and SPIR-V shaders (`.spv` or magic `03 02 23 07` / `07 23 02 03`) not
   on the runtime's SHA-256 allowlist.
4. Game module names (`main`, `sdk`, `subsdk0`, `subsdk1`, `main.npdm`, `rtld`, `eboot.bin`, `eboot.elf`,
   `mkw.elf`) and binary headers `NSO0`, `NRO0`, `NUP\\x01`, `SELF` (`0x1D3D154F`) or a `.ffpkg` UFS2 superblock.
5. Forbidden files hidden inside archives or appended to the end of an `.exe` executable.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile

SPIRV_MAGIC_LE = b"\x03\x02\x23\x07"
SPIRV_MAGIC_BE = b"\x07\x23\x02\x03"

FORBIDDEN_MAGICS: tuple[tuple[bytes, str], ...] = (
    (b"NSO0", "Switch executable binary (NSO0)"),
    (b"NRO0", "Switch dynamic module (NRO0)"),
    (b"NUP\x01", "Game package (.nup)"),
    (b"\x4f\x15\x3d\x1d", "Signed PS5 executable (eboot.bin / SELF)"),
)

FORBIDDEN_BYTES: tuple[tuple[bytes, str], ...] = (
    (bytes.fromhex("d00e4f399e411d06"), "binary build_id of exefs/main 1.8.0 (d00e4f399e411d06)"),
    (bytes.fromhex("9e244438c3d8ef1c"), "binary build_id of exefs/main 1.0.0 (9e244438c3d8ef1c)"),
)

FORBIDDEN_FILENAMES: frozenset[str] = frozenset({
    "eboot.bin",
    "eboot.elf",
    "mkw.elf",
    "main",
    "sdk",
    "subsdk0",
    "subsdk1",
    "main.npdm",
    "rtld",
    "layout.h",
    "layout.json",
    "patches.h",
})

GENERATED_C_GLOBS: tuple[str, ...] = (
    "main_*.c",
    "sdk_*.c",
    "subsdk0_*.c",
    "subsdk1_*.c",
)

FORBIDDEN_SUFFIXES: frozenset[str] = frozenset({
    ".nup",
    ".ffpkg",
    ".ffpfsc",
    ".nsp",
    ".xci",
})

LIFTED_C_FUNC_RE = re.compile(rb"\bf_7[0-9a-f]{9}\s*\(")
LIFTED_SYM_RE = re.compile(r"^_?(?:f_7[0-9a-f]{9}|f_700|f_710|guest_main_)")

# Explicit allowlist (lowercase SHA-256) for the runtime's own SPIR-V if they are packaged as loose .spv files.
ALLOWED_RUNTIME_SPV_SHA256: frozenset[str] = frozenset()

ONEFILE_MAGIC = b"PWBLDR01"
UFS2_MAGIC = 0x19540119
UFS2_SBLOCK_OFFSET = 65536 + 1372


def find_llvm_nm(explicit: Path | None = None) -> Path:
    """Finds a working llvm-nm or nm binary; raises RuntimeError if there is none."""
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit)
    here = Path(__file__).resolve().parent
    for rel in ("tools/llvm-nm", "tools/llvm-nm.exe", "../toolchain/llvm-nm"):
        candidates.append((here / rel).resolve())
    for name in ("llvm-nm", "llvm-nm-18", "llvm-nm-19", "nm"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for cand in candidates:
        if cand.is_file() and os.access_ok(cand):
            return cand
    raise RuntimeError(
        "llvm-nm (or nm) not found in --llvm-nm, tools/ or PATH; the .o/.a symbol audit is mandatory."
    )


def os_access_exec(p: Path) -> bool:
    try:
        res = subprocess.run([str(p), "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


class os:  # helper namespace for access check
    @staticmethod
    def access_ok(p: Path) -> bool:
        return os_access_exec(p)


def scan_stream_for_forbidden_bytes(path: Path, label: str, violations: list[str]) -> bytes:
    """Reads the whole file in chunks overlapping by 31 bytes, looking for FORBIDDEN_BYTES and LIFTED_C_FUNC_RE."""
    overlap = 31
    chunk_size = 256 * 1024
    head = b""
    tail = b""
    is_c_or_h = path.suffix.lower() in (".c", ".h", ".cc", ".cpp")
    found_bytes: set[str] = set()
    found_c_re = False

    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            if not head:
                head = chunk[:64]
            buf = tail + chunk
            for seq, desc in FORBIDDEN_BYTES:
                if desc not in found_bytes and seq in buf:
                    violations.append(f"{label}: contains a forbidden byte sequence ({desc})")
                    found_bytes.add(desc)
            if is_c_or_h and not found_c_re and LIFTED_C_FUNC_RE.search(buf):
                violations.append(f"{label}: C code defines a function lifted from the game (f_7xxxxxxxxx)")
                found_c_re = True
            tail = buf[-overlap:] if len(buf) >= overlap else buf
    return head


def check_ufs2_superblock(path: Path) -> bool:
    try:
        if path.stat().st_size < UFS2_SBLOCK_OFFSET + 4:
            return False
        with path.open("rb") as f:
            f.seek(UFS2_SBLOCK_OFFSET)
            magic = struct.unpack("<I", f.read(4))[0]
        return magic == UFS2_MAGIC
    except OSError:
        return False


def check_symbols_with_nm(path: Path, label: str, llvm_nm: Path, violations: list[str]) -> None:
    """Inspects every symbol defined in a .o or in every member of a .a."""
    try:
        proc = subprocess.run(
            [str(llvm_nm), "--defined-only", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=30,
        )
    except Exception as e:
        violations.append(f"{label}: error running {llvm_nm}: {e}")
        return
    if proc.returncode != 0:
        violations.append(f"{label}: {llvm_nm.name} failed with code {proc.returncode}: {proc.stderr.strip()[:200]}")
        return
    for line in proc.stdout.splitlines():
        line_s = line.strip()
        if not line_s or line_s.endswith(":"):
            continue
        parts = line_s.split()
        sym = parts[-1]
        if LIFTED_SYM_RE.match(sym):
            violations.append(f"{label}: contains a symbol lifted from the game ({sym})")
            return


def extract_zstd_stream(zst_data: bytes | Path, dst_tar: Path) -> None:
    """Decompresses a .zst stream using the zstandard Python module or the zstd binary."""
    try:
        import zstandard as zstd  # type: ignore
        dctx = zstd.ZstdDecompressor()
        if isinstance(zst_data, Path):
            with zst_data.open("rb") as ifh, dst_tar.open("wb") as ofh:
                dctx.copy_stream(ifh, ofh)
        else:
            dst_tar.write_bytes(dctx.decompress(zst_data))
        return
    except ImportError:
        pass
    zstd_bin = shutil.which("zstd")
    if not zstd_bin:
        raise RuntimeError("The 'zstandard' Python module or the 'zstd' binary is needed to audit .zst files")
    if isinstance(zst_data, Path):
        subprocess.run([zstd_bin, "-d", "-q", "-f", str(zst_data), "-o", str(dst_tar)], check=True)
    else:
        tmp_in = dst_tar.with_suffix(".zst.tmp")
        tmp_in.write_bytes(zst_data)
        try:
            subprocess.run([zstd_bin, "-d", "-q", "-f", str(tmp_in), "-o", str(dst_tar)], check=True)
        finally:
            tmp_in.unlink(missing_ok=True)


def check_onefile_payload(path: Path, label: str, llvm_nm: Path, violations: list[str], allowed_spv: set[str]) -> None:
    """If an executable ends with [uint64_t offset][magic == 'PWBLDR01'], extracts and audits its Zstd/tar payload."""
    try:
        size = path.stat().st_size
        if size < 24:
            return
        with path.open("rb") as f:
            f.seek(size - 16)
            footer = f.read(16)
        payload_off, magic = struct.unpack("<Q8s", footer)
        if magic != ONEFILE_MAGIC:
            return
        if payload_off >= size - 16:
            violations.append(f"{label}: PWBLDR01 trailer with an invalid payload_offset ({payload_off})")
            return
        with path.open("rb") as f:
            f.seek(payload_off)
            payload = f.read(size - 16 - payload_off)
    except OSError as e:
        violations.append(f"{label}: error reading the PWBLDR01 trailer: {e}")
        return

    with tempfile.TemporaryDirectory(prefix="verify_onefile_") as td:
        td_path = Path(td)
        tar_path = td_path / "payload.tar"
        try:
            extract_zstd_stream(payload, tar_path)
            extract_dir = td_path / "extracted"
            extract_dir.mkdir()
            with tarfile.open(tar_path, "r:*") as tf:
                tf.extractall(extract_dir, filter="data")
        except Exception as e:
            violations.append(f"{label}: could not extract the PWBLDR01 payload to audit it: {e}")
            return
        scan_path(extract_dir, f"{label}[PWBLDR01]", llvm_nm, violations, allowed_spv)


def scan_archive(path: Path, label: str, llvm_nm: Path, violations: list[str], allowed_spv: set[str]) -> None:
    """Recursively extracts containers (.zip, .tar, .tar.gz, .tgz, .tar.zst, .AppImage, .dmg) and audits them."""
    name_low = path.name.lower()
    with tempfile.TemporaryDirectory(prefix="verify_arc_") as td:
        td_path = Path(td)
        out_dir = td_path / "out"
        out_dir.mkdir()
        try:
            if name_low.endswith(".zip"):
                with zipfile.ZipFile(path, "r") as zf:
                    zf.extractall(out_dir)
            elif name_low.endswith((".tar.zst", ".tzst")):
                tar_tmp = td_path / "inner.tar"
                extract_zstd_stream(path, tar_tmp)
                with tarfile.open(tar_tmp, "r:*") as tf:
                    tf.extractall(out_dir, filter="data")
            elif name_low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
                with tarfile.open(path, "r:*") as tf:
                    tf.extractall(out_dir, filter="data")
            elif name_low.endswith(".appimage"):
                # Try --appimage-extract, or extraction as an archive if it is squashfs/tar
                res = subprocess.run(
                    [str(path), "--appimage-extract"],
                    cwd=str(out_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=60,
                )
                if res.returncode != 0:
                    unsquash = shutil.which("unsquashfs")
                    if unsquash:
                        subprocess.run([unsquash, "-d", str(out_dir / "squashfs-root"), str(path)], check=True)
                    else:
                        raise RuntimeError("Could not extract the .AppImage to audit its contents")
            elif name_low.endswith(".dmg"):
                seven_z = shutil.which("7z")
                if seven_z:
                    subprocess.run([seven_z, "x", "-y", f"-o{out_dir}", str(path)], check=True, stdout=subprocess.PIPE)
                elif sys.platform == "darwin":
                    mnt = td_path / "mnt"
                    mnt.mkdir()
                    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mnt), str(path)], check=True, stdout=subprocess.PIPE)
                    try:
                        scan_path(mnt, f"{label}[dmg]", llvm_nm, violations, allowed_spv)
                        return
                    finally:
                        subprocess.run(["hdiutil", "detach", str(mnt), "-force"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                else:
                    raise RuntimeError("7z or macOS hdiutil is needed to audit the contents of a .dmg")
        except Exception as e:
            violations.append(f"{label}: error opening the archive for auditing: {e}")
            return
        scan_path(out_dir, f"{label}!", llvm_nm, violations, allowed_spv)


def is_archive_name(name_low: str) -> bool:
    return name_low.endswith((
        ".zip",
        ".tar",
        ".tar.gz",
        ".tgz",
        ".tar.bz2",
        ".tar.xz",
        ".tar.zst",
        ".tzst",
        ".appimage",
        ".dmg",
    ))


def scan_file(path: Path, label: str, llvm_nm: Path, violations: list[str], allowed_spv: set[str]) -> None:
    name = path.name
    name_low = name.lower()
    suffix_low = path.suffix.lower()

    if name in FORBIDDEN_FILENAMES or name_low in FORBIDDEN_FILENAMES:
        violations.append(f"{label}: blocked file name ({name})")

    if suffix_low in FORBIDDEN_SUFFIXES:
        violations.append(f"{label}: blocked file extension ({suffix_low})")

    for pat in GENERATED_C_GLOBS:
        if fnmatch.fnmatch(name_low, pat):
            violations.append(f"{label}: generated C file of the game ({name})")
            break

    head = scan_stream_for_forbidden_bytes(path, label, violations)

    for magic, desc in FORBIDDEN_MAGICS:
        if head.startswith(magic):
            violations.append(f"{label}: blocked binary header ({desc})")

    if check_ufs2_superblock(path):
        violations.append(f"{label}: contains the UFS2 superblock of a .ffpkg image")

    is_spv_magic = head.startswith(SPIRV_MAGIC_LE) or head.startswith(SPIRV_MAGIC_BE)
    if suffix_low == ".spv" or is_spv_magic:
        digest = hashlib.sha256(path.read_bytes()).hexdigest().lower()
        if digest not in allowed_spv:
            violations.append(f"{label}: SPIR-V shader not on the runtime allowlist (sha256 {digest[:16]}...)")

    if suffix_low in (".o", ".a", ".obj", ".lib"):
        check_symbols_with_nm(path, label, llvm_nm, violations)

    # If it has a PWBLDR01 self-extracting trailer (.exe or one-file Linux binary), extract and audit it
    check_onefile_payload(path, label, llvm_nm, violations, allowed_spv)

    # If it is an archive/image (.zip, .tar.zst, .AppImage, .dmg...), audit its contents recursively
    if is_archive_name(name_low):
        scan_archive(path, label, llvm_nm, violations, allowed_spv)


def scan_path(root: Path, prefix: str, llvm_nm: Path, violations: list[str], allowed_spv: set[str]) -> None:
    if root.is_file():
        scan_file(root, prefix or str(root), llvm_nm, violations, allowed_spv)
        return
    for p in sorted(root.rglob("*")):
        if ".git" in p.parts or not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        label = f"{prefix}/{rel}" if prefix else rel
        scan_file(p, label, llvm_nm, violations, allowed_spv)


def verify_directory_clean(
    root: Path,
    llvm_nm: Path | None = None,
    allowed_spv_sha256: set[str] | None = None,
) -> list[str]:
    """Runs every check on `root` (a directory or a final package) and raises SystemExit(1) on any violation."""
    nm_bin = find_llvm_nm(llvm_nm)
    allowed = {h.lower() for h in (allowed_spv_sha256 or ALLOWED_RUNTIME_SPV_SHA256)}
    violations: list[str] = []
    scan_path(root, str(root), nm_bin, violations, allowed)
    if violations:
        for v in violations:
            print(f"[BLOCKED] {v}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: {root} passed the verify_clean_repo technical checks (using {nm_bin.name}).")
    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audits a directory or final package for leaked game binaries/code.")
    parser.add_argument("targets", nargs="*", default=["."], help="Directories or final packages (.exe, .AppImage, .dmg, .zip) to audit.")
    parser.add_argument("--llvm-nm", type=Path, default=None, help="Explicit path to llvm-nm.")
    parser.add_argument(
        "--allow-spv-sha256",
        action="append",
        default=[],
        help="SHA-256 of an allowed SPIR-V shader of the runtime's own (repeatable).",
    )
    args = parser.parse_args(argv)
    nm_bin = find_llvm_nm(args.llvm_nm)
    allowed = {h.lower() for h in args.allow_spv_sha256} | set(ALLOWED_RUNTIME_SPV_SHA256)
    for t in args.targets:
        verify_directory_clean(Path(t), llvm_nm=nm_bin, allowed_spv_sha256=allowed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
