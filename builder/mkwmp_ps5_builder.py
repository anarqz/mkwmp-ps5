#!/usr/bin/env python3
"""MKWMP-PS5 Builder: builds the MKWMP package from your own copy of the game and installs it on your PS5.

A small window around the repository's command-line build (ps5/build/toolchain.sh, ps5/build/build.sh,
ps5/package/make_ffpkg.sh) and an FTP upload to the console, for people who do not want a terminal:

  1. Build tools        WSL + Ubuntu 24.04 on Windows (or a Linux PC as root), the MKWMP submodule, the PS5 toolchain
  2. Build the package  the user's .nup -> port/build/ps5-install/package/PPSA99180.ffpkg
  3. Install on PS5     the package -> /data/homebrew/, the .nup -> /data/homebrew/PPSA99180/mkwmp/ (resumable FTP)

Python 3 standard library only (no pip). No network access other than the PS5's FTP server the user types in.

    python3 builder/mkwmp_ps5_builder.py              the window
    python3 builder/mkwmp_ps5_builder.py --selftest   build the window, run the checks, print them, exit
"""
from __future__ import annotations

import collections
import ftplib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

IS_WINDOWS = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)                  # the single .exe (builder/build_exe.ps1, PyInstaller)


def source_root() -> Path:
    """The MKWMP-PS5 source the build runs from.

    From a checkout: the repository around builder/. From the single .exe: the source it carries (source.tar.gz, the
    repository and its mkwmp/ submodule at the commit the .exe was made from, with VERSION), unpacked once per version
    into %LOCALAPPDATA%/MKWMP-PS5/source-<version>: a player downloads one file, and the build stays exactly the one
    that .exe was made with."""
    if not FROZEN:
        return Path(__file__).resolve().parent.parent
    import tarfile
    bundle = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    version = (bundle / "VERSION").read_text(encoding="utf-8").strip() or "dev"
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "MKWMP-PS5"
    dest = base / f"source-{version}"
    done = dest / ".unpacked"
    if not done.exists():
        tmp = base / f"source-{version}.part"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        with tarfile.open(bundle / "source.tar.gz") as tar:
            tar.extractall(tmp, filter="data")      # "data": no absolute paths, links out of the folder or devices
        shutil.rmtree(dest, ignore_errors=True)
        tmp.rename(dest)
        done.write_text(version, encoding="utf-8")
    return dest


REPO = source_root()
DISTRO = "Ubuntu-24.04"
PACKAGE = REPO / "port" / "build" / "ps5-install" / "package" / "PPSA99180.ffpkg"
SUBMODULE_MARKER = REPO / "mkwmp" / "native" / "probe" / "build_builtin.py"
TC_FILES = ("/tc/mkw/bin/ps5cc", "/tc/mkw/deps/include/SDL3/SDL_version.h")   # toolchain.sh's result
DISK_NEEDED_GB = 120

# Where things go on the console (ShadowMountPlus + an FTP server such as ftpsrv)
HOMEBREW = "/data/homebrew"
TITLE_DIR = HOMEBREW + "/PPSA99180"
DATA_DIR = TITLE_DIR + "/mkwmp"                         # saves, settings and the .nup: never deleted or overwritten
PKG_REMOTE = HOMEBREW + "/PPSA99180.ffpkg"
FOLDER_INSTALL_ITEMS = ("eboot.bin", "sce_sys", "sce_module")   # a folder install of the same title id
DEFAULT_PORT = 2121

# The build's steps in the order build.sh prints them ("==> <step>"), with a rough share of a first build's time.
# Steps already done are skipped by build.sh, so the bar jumps to the position of the step it reports next.
BUILD_STEPS = [
    ("sync", 2), ("apt", 1), ("uv", 1), ("sysroot", 3), ("deps", 12), ("uvsync", 2), ("exefs", 4), ("gen", 20),
    ("spec", 2), ("extract", 8), ("pairs", 3), ("translate", 14), ("pack", 2), ("builtin", 2), ("build", 24),
    ("link", 2), ("package", 6),
]
STEP_LABELS = {
    "sync": "Copying the source to the Linux disk", "apt": "Installing build packages", "uv": "Installing uv",
    "sysroot": "Preparing the system headers", "deps": "Building the console libraries", "uvsync": "Preparing Python",
    "exefs": "Reading your game's code", "gen": "Translating the game code (long)", "spec": "Preparing the GPU spec",
    "extract": "Extracting the shaders", "pairs": "Pairing the shaders", "translate": "Translating the shaders (long)",
    "pack": "Packing the shaders", "builtin": "Building the MKWMP mod", "build": "Compiling the game (long)",
    "link": "Linking the title", "package": "Writing the package (.ffpkg)",
}

# The bash run inside Linux. The scripts are copied with their CRLFs stripped (a Windows checkout may have them), so
# REPO is passed in: the copy lives in /root, not in the repository. Arguments come as $1.. (no quoting games).
RUN_TOOLCHAIN = (
    'set -eo pipefail; export REPO="$1"; '
    "tr -d '\\r' < \"$REPO/ps5/build/toolchain.sh\" > /root/mkwmp-builder-toolchain.sh; "
    "bash /root/mkwmp-builder-toolchain.sh"
)
RUN_BUILD = (
    'set -eo pipefail; export REPO="$1"; '
    "tr -d '\\r' < \"$REPO/ps5/build/build.sh\" > /root/mkwmp-builder-build.sh; "
    "tr -d '\\r' < \"$REPO/ps5/package/make_ffpkg.sh\" > /root/mkwmp-builder-ffpkg.sh; "
    'bash /root/mkwmp-builder-build.sh "$2"; '
    'echo "==> package"; mkdir -p /root/mkwmp-build; '
    "bash /root/mkwmp-builder-ffpkg.sh 2>&1 | tee /root/mkwmp-build/package.log "
    '|| { echo "FAILED: package (log /root/mkwmp-build/package.log)"; exit 1; }'
)


# ---------------------------------------------------------------------------------------------------------------------
# Helpers without a window (unit-tested in builder/tests)
# ---------------------------------------------------------------------------------------------------------------------

def win_to_wsl(path: str, distro: str = DISTRO) -> str | None:
    """A Windows path as WSL sees it: C:\\a\\b -> /mnt/c/a/b, \\\\wsl$\\<distro>\\x -> /x. None when WSL cannot reach it
    (a network share, another distro's files)."""
    p = str(path)
    m = re.match(r"^([A-Za-z]):[\\/]*(.*)$", p)
    if m:
        rest = m.group(2).replace("\\", "/").strip("/")
        return f"/mnt/{m.group(1).lower()}" + (f"/{rest}" if rest else "")
    m = re.match(r"^[\\/]{2}(?:wsl\$|wsl\.localhost)[\\/]([^\\/]+)[\\/]?(.*)$", p, re.IGNORECASE)
    if m and m.group(1).lower() == distro.lower():
        return "/" + m.group(2).replace("\\", "/").strip("/")
    return None


def decode_wsl_output(data: bytes) -> str:
    """wsl.exe's own messages (--status, -l) are UTF-16LE unless WSL_UTF8=1 is honoured; Linux programs print UTF-8."""
    if data.startswith(b"\xff\xfe"):
        data = data[2:]
    if b"\x00" in data:
        return data.decode("utf-16-le", errors="ignore").replace("\x00", "")
    return data.decode("utf-8", errors="replace")


def parse_distros(text: str) -> list[str]:
    return [line.strip() for line in text.replace("\r", "").split("\n") if line.strip()]


def version_name(number: str) -> str:
    """build.sh's version number to what players know: 180 -> 1.8.0."""
    return ".".join(number) if number.isdigit() and len(number) == 3 else number


class BuildProgress:
    """Follows build.sh's (and our package step's) output and says where the build is."""

    def __init__(self, steps=BUILD_STEPS):
        self.order = [name for name, _ in steps]
        self.weights = dict(steps)
        self.total = sum(self.weights.values())
        self.step: str | None = None
        self.version: str | None = None      # "1.9.0"
        self.built = False
        self.failed_step: str | None = None
        self.failed_log: str | None = None

    def feed(self, line: str) -> None:
        line = line.strip()
        m = re.match(r"^FAILED: (\S+)(?: \(log (.+)\))?", line)
        if m:
            self.failed_step, self.failed_log = m.group(1), m.group(2)
            return
        if not line.startswith("==> "):
            return
        body = line[4:]
        m = re.match(r"^game version (\d+)", body)
        if m:
            self.version = version_name(m.group(1))
        elif body.startswith("BUILT:"):
            self.built = True
        else:
            name = body.split()[0] if body.split() else ""
            if name in self.weights:
                self.step = name

    def fraction(self, finished: bool = False) -> float:
        """0..1: the share of the steps before the current one (they are done or were skipped)."""
        if finished:
            return 1.0
        if self.step is None:
            return 0.0
        done = sum(self.weights[n] for n in self.order[: self.order.index(self.step)])
        return done / self.total

    def label(self) -> str:
        return STEP_LABELS.get(self.step or "", "Starting") if self.step else "Starting"


def plan_upload(local_size: int, remote_size: int | None, resume_ok: bool, overwrite_ok: bool) -> tuple[str, int]:
    """What to do with one file: ("skip"|"resume"|"fresh"|"conflict", the offset to send from).

    resume_ok: the remote file is known to be (a part of) this very local file, so a smaller one is resumed with REST
    and one of the same size is already there. overwrite_ok: a remote file that is not ours may be replaced (the package
    is meant to be updated in place; the .nup never is: a different one goes to backup/ first)."""
    if remote_size is None:
        return "fresh", 0
    if resume_ok and remote_size == local_size:
        return "skip", local_size
    if resume_ok and remote_size < local_size:
        return "resume", remote_size
    return ("fresh", 0) if overwrite_ok else ("conflict", 0)


def nup_conflicts(entries, our_name: str, our_size: int) -> list[str]:
    """The .nup files in the data folder that are not (a part of) ours: the title wants exactly one there."""
    out = []
    for name, size, is_dir in entries:
        if is_dir or not name.lower().endswith(".nup"):
            continue
        if name != our_name or (size is not None and size > our_size):
            out.append(name)
    return out


def same_size_nup(entries, our_size: int) -> str | None:
    """The name of a .nup in the data folder with exactly our size (the same game under another name), else None. A
    .nup is about 22 GB: two different dumps of one size are not a case to plan for."""
    for name, size, is_dir in entries:
        if not is_dir and name.lower().endswith(".nup") and size == our_size:
            return name
    return None


def parse_list_lines(lines) -> list:
    """[(name, size or None, is_dir)] from Unix-style LIST lines ("-rwxrwxrwx 1 0 0 23541004803 Dec 03 16:15 Mario Kart
    World.nup"): eight fields, then the name, which may hold spaces. "." and ".." and lines of another shape are left
    out."""
    out = []
    for line in lines:
        parts = line.split(None, 8)
        if len(parts) < 9 or not parts[0] or parts[0][0] not in "-dl":
            continue
        name = parts[8]
        if name in (".", ".."):
            continue
        is_dir = parts[0][0] == "d"
        out.append((name, None if is_dir or not parts[4].isdigit() else int(parts[4]), is_dir))
    return out


def fmt_size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def fmt_duration(seconds: float) -> str:
    s = int(max(0, seconds))
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class RateMeter:
    """Transfer speed over the last few seconds (a whole-run average hides a stall, one sample is too jumpy)."""

    def __init__(self, window: float = 5.0):
        self.window = window
        self.samples: collections.deque = collections.deque()

    def add(self, total_bytes: int, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.samples.append((now, total_bytes))
        while len(self.samples) > 2 and now - self.samples[0][0] > self.window:
            self.samples.popleft()

    def speed(self) -> float:
        if len(self.samples) < 2:
            return 0.0
        (t0, b0), (t1, b1) = self.samples[0], self.samples[-1]
        return (b1 - b0) / (t1 - t0) if t1 > t0 else 0.0


class Cancelled(Exception):
    pass


class Ps5Ftp:
    """The few FTP operations the install needs, over an ftplib.FTP (or a stand-in in the tests). Never deletes."""

    def __init__(self, ftp):
        self.ftp = ftp

    @classmethod
    def connect(cls, host: str, port: int, timeout: float = 20) -> "Ps5Ftp":
        ftp = ftplib.FTP()
        ftp.connect(host, port, timeout=timeout)
        ftp.login()                 # anonymous: what ftpsrv and the other console FTP servers take
        ftp.set_pasv(True)
        return cls(ftp)

    def close(self) -> None:
        try:
            self.ftp.quit()
        except Exception:
            try:
                self.ftp.close()
            except Exception:
                pass

    def size(self, path: str) -> int | None:
        """The size of a remote file, None when there is none."""
        try:
            self.ftp.voidcmd("TYPE I")      # SIZE is defined for binary mode
            n = self.ftp.size(path)
            return int(n) if n is not None else None
        except ftplib.error_perm:
            return None

    def isdir(self, path: str) -> bool:
        try:
            self.ftp.cwd(path)
        except ftplib.error_perm:
            return False
        self.ftp.cwd("/")
        return True

    def listdir(self, path: str):
        """[(name, size or None, is_dir)], or None when the folder does not exist.

        The listing is taken from inside the folder (CWD, then MLSD or LIST with no argument): the PS5's ftpsrv (v0.22)
        ignores MLSD's path and lists the current folder, so "MLSD /data/homebrew/PPSA99180/mkwmp" answered with the
        root's entries and the install missed the .nup there. It has no NLST (502). LIST is the fallback: Unix lines,
        whose name (the 9th field on) may hold spaces ("Mario Kart World.nup")."""
        try:
            self.ftp.cwd(path)
        except ftplib.error_perm:
            return None
        try:
            try:
                return [(n, int(f["size"]) if "size" in f else None, f.get("type", "").lower() == "dir")
                        for n, f in self.ftp.mlsd(facts=["type", "size"]) if n not in (".", "..")
                        and f.get("type", "").lower() not in ("cdir", "pdir")]
            except (ftplib.error_perm, ftplib.error_proto, AttributeError):
                pass
            lines: list[str] = []
            try:
                self.ftp.retrlines("LIST", lines.append)
            except ftplib.error_perm:       # some servers answer an empty folder with 550
                return []
            return parse_list_lines(lines)
        finally:
            self.ftp.cwd("/")

    def exists(self, path: str) -> bool:
        return self.size(path) is not None or self.isdir(path)

    def makedirs(self, path: str) -> None:
        cur = ""
        for part in [p for p in path.split("/") if p]:
            cur += "/" + part
            if not self.isdir(cur):
                try:
                    self.ftp.mkd(cur)
                except ftplib.error_perm:
                    if not self.isdir(cur):
                        raise

    def rename(self, src: str, dst: str) -> None:
        self.ftp.rename(src, dst)       # RNFR/RNTO: on the same drive it is instant, nothing is copied

    def free_space(self, path: str) -> int | None:
        """Free bytes, when the server knows AVBL (optional: many do not)."""
        try:
            nums = re.findall(r"\d+", self.ftp.sendcmd(f"AVBL {path}")[3:])
            return int(nums[-1]) if nums else None
        except Exception:
            return None

    def upload(self, local: str, remote: str, offset: int, on_progress, cancel: threading.Event,
               blocksize: int = 1 << 20) -> None:
        """Sends the local file from offset (REST + STOR, or APPE where REST is not supported). Cancel stops between
        blocks; what arrived stays, so a later upload resumes."""
        self.ftp.voidcmd("TYPE I")
        with open(local, "rb") as f:
            f.seek(offset)
            if offset:
                try:
                    conn = self.ftp.transfercmd(f"STOR {remote}", rest=offset)
                except ftplib.error_perm:
                    conn = self.ftp.transfercmd(f"APPE {remote}")
            else:
                conn = self.ftp.transfercmd(f"STOR {remote}")
            sent = offset
            try:
                while True:
                    if cancel.is_set():
                        raise Cancelled()
                    buf = f.read(blocksize)
                    if not buf:
                        break
                    conn.sendall(buf)
                    sent += len(buf)
                    on_progress(sent)
            except BaseException:
                conn.close()
                try:
                    self.ftp.voidresp()
                except Exception:
                    pass
                raise
            conn.close()
            self.ftp.voidresp()


# ---------------------------------------------------------------------------------------------------------------------
# Running things: WSL on Windows, bash on Linux
# ---------------------------------------------------------------------------------------------------------------------

def _no_window() -> dict:
    """No console window flashing up for each wsl/git call when started with pythonw."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if IS_WINDOWS else {}


def run_quiet(cmd, timeout: float = 60) -> tuple[int, str]:
    env = dict(os.environ, WSL_UTF8="1")
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           timeout=timeout, env=env, **_no_window())
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    return r.returncode, decode_wsl_output(r.stdout)


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def linux_command(script: str, *args: str) -> list[str]:
    """The command that runs a bash script as root in the build machine, args as $1, $2..."""
    if IS_WINDOWS:
        # -e: no default shell in between, the arguments reach bash as they are (spaces in a game's file name)
        return ["wsl", "-d", DISTRO, "-u", "root", "-e", "bash", "-c", script, "mkwmp-builder", *args]
    base = ["bash", "-c", script, "mkwmp-builder", *args]
    return base if is_root() else ["pkexec", *base]


def repo_linux_path() -> str | None:
    return win_to_wsl(str(REPO)) if IS_WINDOWS else str(REPO)


def check_environment() -> list[dict]:
    """The status lines of step 1: [{key, ok, text, action}] (action: a button the window offers). ok None = info."""
    rows = []
    tc_ready = False
    if IS_WINDOWS:
        wsl = shutil.which("wsl")
        rc = run_quiet(["wsl", "--status"], 30)[0] if wsl else 127
        if not wsl or rc == 127:
            rows.append(dict(key="wsl", ok=False, text="WSL is not installed", action="install_wsl"))
            rows.append(dict(key="distro", ok=False, text=f"{DISTRO} is not installed", action=None))
        else:
            rows.append(dict(key="wsl", ok=True, text="WSL is installed", action=None))
            distros = parse_distros(run_quiet(["wsl", "-l", "-q"], 30)[1])
            have = any(d.lower() == DISTRO.lower() for d in distros)
            rows.append(dict(key="distro", ok=have, text=f"{DISTRO} is installed" if have else
                             f"{DISTRO} is not installed", action=None if have else "install_wsl"))
            if have:
                test = ["wsl", "-d", DISTRO, "-u", "root", "-e", "sh", "-c",
                        " && ".join(f"test -e '{p}'" for p in TC_FILES)]
                tc_ready = run_quiet(test, 120)[0] == 0
    else:
        root = is_root()
        rows.append(dict(key="root", ok=root or bool(shutil.which("pkexec")),
                         text="Running as root" if root else
                         ("Not root: the build will ask for your password (pkexec)" if shutil.which("pkexec") else
                          "Not root: start this tool with sudo (sudo ./builder/mkwmp-ps5-builder.sh)"), action=None))
        tc_ready = all(os.path.exists(p) for p in TC_FILES)
    sub = SUBMODULE_MARKER.is_file()
    rows.append(dict(key="submodule", ok=sub, text="MKWMP source is present" if sub else
                     "MKWMP source (mkwmp/ submodule) is missing",
                     action=None if sub else ("submodule" if shutil.which("git") and (REPO / ".git").exists()
                                              else "submodule_help")))
    linux_ok = all(r["ok"] for r in rows if r["key"] in ("wsl", "distro"))
    rows.append(dict(key="toolchain", ok=tc_ready, text="PS5 build tools are ready" if tc_ready else
                     "PS5 build tools are not set up yet", action=None if tc_ready or not linux_ok else "toolchain"))
    try:
        disk = (os.environ.get("SystemDrive", "C:") + "\\") if IS_WINDOWS else "/"
        free = shutil.disk_usage(disk).free / 1024 ** 3
        rows.append(dict(key="disk", ok=None if free >= DISK_NEEDED_GB else False,
                         text=f"{free:.0f} GB free on {disk} (a first build needs about {DISK_NEEDED_GB} GB)",
                         action=None))
    except OSError:
        pass
    return rows


def settings_path() -> Path:
    if IS_WINDOWS:
        return Path(os.environ.get("APPDATA", Path.home())) / "MKWMP-PS5" / "builder.json"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "mkwmp-ps5" / "builder.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    try:
        p = settings_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2), "utf-8")
    except OSError:
        pass    # remembering is a convenience; never fail a build or an install over it


def open_folder(path: Path) -> None:
    if IS_WINDOWS:
        os.startfile(str(path))     # noqa: the Explorer window
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ---------------------------------------------------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------------------------------------------------

try:    # the helpers above are tested where tkinter may be missing (a bare Linux python3)
    import tkinter as tk                                  # noqa: E402
    from tkinter import filedialog, messagebox, ttk      # noqa: E402
except ImportError:
    tk = None

GREEN, RED, ORANGE, GREY = "#1b7f2a", "#b3261e", "#a65d00", "#555555"


class App:
    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.ui_queue: queue.Queue = queue.Queue()
        self.busy = False
        self.proc: subprocess.Popen | None = None
        self.cancel = threading.Event()
        self.log_lines: collections.deque = collections.deque(maxlen=500)
        self.job_started = 0.0
        self.nup = tk.StringVar(value=self.settings.get("nup", ""))
        self.host = tk.StringVar(value=self.settings.get("ps5_host", ""))
        self.port = tk.StringVar(value=str(self.settings.get("ps5_port", DEFAULT_PORT)))
        self.up_pkg = tk.BooleanVar(value=True)
        self.up_nup = tk.BooleanVar(value=True)

        root.title("MKWMP-PS5 Builder")
        root.geometry("780x660")
        root.minsize(680, 560)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        ttk.Label(root, text="Build MKWMP for your PS5 from your own copy of Mario Kart World, then install it.\n"
                             "Go through the three steps in order. The package you build is for you only: never share it.",
                  justify="left").pack(fill="x", padx=12, pady=(10, 4))
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=4)
        self._build_tab1()
        self._build_tab2()
        self._build_tab3()
        self._build_log()
        self.refresh_nup()
        self.refresh_package()
        root.after(100, self.poll)

    # ----- plumbing: workers never touch widgets, they queue callables for the UI thread -----

    def ui(self, fn, *args) -> None:
        self.ui_queue.put((fn, args))

    def poll(self) -> None:
        try:
            while True:
                fn, args = self.ui_queue.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def ask(self, kind: str, title: str, message: str):
        """A dialog from a worker thread: shown by the UI thread, the worker waits for the answer."""
        done, box = threading.Event(), {}

        def show():
            box["answer"] = getattr(messagebox, kind)(title, message, parent=self.root)
            done.set()
        self.ui(show)
        done.wait()
        return box["answer"]

    def start_job(self, target, *args) -> None:
        if self.busy:
            messagebox.showinfo("Busy", "Something is already running. Wait for it to finish.", parent=self.root)
            return
        self.busy = True
        self.cancel.clear()
        self.job_started = time.monotonic()
        self.set_buttons()

        def run():
            try:
                target(*args)
            except Exception as e:     # a worker must never die silently: say what happened
                self.ui(self.log, f"ERROR: {e!r}")
                self.ui(messagebox.showerror, "Error", str(e))
            finally:
                self.ui(self.job_done)
        threading.Thread(target=run, daemon=True).start()

    def job_done(self) -> None:
        self.busy = False
        self.proc = None
        self.set_buttons()
        self.refresh_package()

    def set_buttons(self) -> None:
        state = "disabled" if self.busy else "normal"
        for b in (self.btn_check, self.btn_build, self.btn_test, self.btn_install, self.btn_pick, self.btn_pick3):
            b.configure(state=state)
        for b in self.action_buttons:
            b.configure(state=state)
        self.btn_cancel.configure(state="normal" if self.busy and self.uploading else "disabled")

    def log(self, line: str) -> None:
        self.log_lines.append(line)
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line + "\n")
        extra = int(self.log_text.index("end-1c").split(".")[0]) - 501
        if extra > 0:
            self.log_text.delete("1.0", f"{extra + 1}.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def stream(self, cmd, on_line, cwd=None) -> int:
        """Runs a command, hands each output line to on_line (worker thread) and the log; returns its exit code."""
        self.ui(self.log, "$ " + " ".join(cmd[:8]) + (" ..." if len(cmd) > 8 else ""))
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, cwd=cwd, **_no_window())
        except FileNotFoundError as e:
            self.ui(self.log, f"cannot start {cmd[0]}: {e}")
            return 127
        for raw in self.proc.stdout:
            for line in raw.decode("utf-8", errors="replace").replace("\r", "\n").split("\n"):
                if line.strip():
                    self.ui(self.log, line.rstrip())
                    on_line(line)
        return self.proc.wait()

    # ----- step 1: build tools -----

    def _build_tab1(self) -> None:
        t = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(t, text="1. Build tools")
        ttk.Label(t, text="The build runs in Linux: on Windows inside WSL (Ubuntu 24.04), set up once. "
                          "This checks what is there.", wraplength=700, justify="left").pack(anchor="w")
        self.env_frame = ttk.Frame(t)
        self.env_frame.pack(fill="x", pady=10)
        self.action_buttons: list[ttk.Button] = []
        self.env_note = ttk.Label(t, text="", wraplength=700, justify="left", foreground=GREY)
        self.env_note.pack(anchor="w", pady=4)
        row = ttk.Frame(t)
        row.pack(fill="x", pady=6)
        self.btn_check = ttk.Button(row, text="Check again", command=self.check_env)
        self.btn_check.pack(side="left")
        self.tc_progress = ttk.Progressbar(t, mode="indeterminate")
        self.tc_status = ttk.Label(t, text="")
        self.tc_status.pack(anchor="w")
        self.root.after(200, self.check_env)

    def check_env(self) -> None:
        if self.busy:
            return
        for w in self.env_frame.winfo_children():
            w.destroy()
        ttk.Label(self.env_frame, text="Checking...").grid(row=0, column=0, sticky="w")
        self.start_job(lambda: self.ui(self.show_env, check_environment()))

    def show_env(self, rows: list[dict]) -> None:
        for w in self.env_frame.winfo_children():
            w.destroy()
        self.action_buttons = []
        actions = {
            "install_wsl": ("Install Ubuntu 24.04 (WSL)", self.install_wsl),
            "submodule": ("Get the MKWMP source (git)", self.get_submodule),
            "submodule_help": ("How to get it", self.submodule_help),
            "toolchain": ("Set up build tools (once, about an hour)", self.setup_toolchain),
        }
        shown = set()
        for i, r in enumerate(rows):
            mark, color = ("OK", GREEN) if r["ok"] else ("--", GREY) if r["ok"] is None else ("NO", RED)
            if r["key"] == "disk" and r["ok"] is False:
                mark, color = ("!", ORANGE)
            ttk.Label(self.env_frame, text=mark, foreground=color, width=4).grid(row=i, column=0, sticky="w")
            ttk.Label(self.env_frame, text=r["text"]).grid(row=i, column=1, sticky="w", padx=4, pady=2)
            if r["action"] and r["action"] not in shown:
                shown.add(r["action"])
                text, fn = actions[r["action"]]
                b = ttk.Button(self.env_frame, text=text, command=fn)
                b.grid(row=i, column=2, sticky="w", padx=8)
                self.action_buttons.append(b)
        ready = all(r["ok"] is not False for r in rows if r["key"] != "disk")
        self.env_note.configure(text="Everything is ready: go on to step 2." if ready else
                                "Fix the lines marked NO, then press Check again.")

    def install_wsl(self) -> None:
        if not IS_WINDOWS:
            return
        if not messagebox.askokcancel(
                "Install Ubuntu 24.04", "Windows will ask for administrator rights, then a console window installs WSL "
                "and Ubuntu 24.04. If it asks for a user name and password, choose any.\n\nWhen it is done (it may ask "
                "you to restart Windows: do so), come back and press Check again.", parent=self.root):
            return
        import ctypes   # ShellExecute "runas": the elevation prompt; cmd /k keeps the window open to read the result
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f"/k wsl --install -d {DISTRO}", None, 1)
        if r <= 32:
            messagebox.showerror("Install Ubuntu 24.04", "It did not start (administrator rights refused?).",
                                 parent=self.root)

    def get_submodule(self) -> None:
        def work():
            rc = self.stream(["git", "-C", str(REPO), "submodule", "update", "--init", "--recursive"], lambda _l: None)
            self.ui(messagebox.showinfo if rc == 0 else messagebox.showerror, "MKWMP source",
                    "Done." if rc == 0 else "git could not get it: see the log below.")
            if rc:
                self.ui(self.show_log, True)
            rows = check_environment()
            self.ui(self.show_env, rows)
        self.start_job(work)

    def submodule_help(self) -> None:
        messagebox.showinfo("MKWMP source", "The mkwmp/ folder is empty. Download the repository again with its "
                            "submodule:\n\ngit clone --recurse-submodules https://github.com/anarqz/mkwmp-ps5.git\n\n"
                            "(the GitHub 'Download ZIP' button leaves mkwmp/ empty).", parent=self.root)

    def setup_toolchain(self) -> None:
        repo = repo_linux_path()
        if not repo:
            messagebox.showerror("Build tools", f"WSL cannot reach {REPO}: put the folder on a local drive.",
                                 parent=self.root)
            return
        if not messagebox.askokcancel("Set up build tools", "This downloads and builds the PS5 toolchain inside "
                                      "Linux. It takes about an hour and needs an internet connection. Keep this window "
                                      "open.", parent=self.root):
            return
        self.tc_progress.pack(fill="x", pady=4)
        self.tc_progress.start(15)

        def work():
            def on_line(line):
                if line.startswith("==> "):
                    self.ui(self.tc_status.configure, {"text": line[4:].strip()})
            rc = self.stream(linux_command(RUN_TOOLCHAIN, repo), on_line)
            self.ui(self.tc_progress.stop)
            self.ui(self.tc_progress.pack_forget)
            self.ui(self.tc_status.configure, {"text": "Build tools are ready." if rc == 0 else
                                               f"Setting up the build tools failed (exit {rc}): see the log below."})
            if rc:
                self.ui(self.show_log, True)
            self.ui(self.show_env, check_environment())
        self.start_job(work)

    # ----- step 2: build the package -----

    def _build_tab2(self) -> None:
        t = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(t, text="2. Build the package")
        ttk.Label(t, text="Your own, decrypted copy of Mario Kart World 1.8.0 or 1.9.0, as one .nup file (about 22 GB).",
                  wraplength=700, justify="left").pack(anchor="w")
        row = ttk.Frame(t)
        row.pack(fill="x", pady=8)
        self.btn_pick = ttk.Button(row, text="Choose your game (.nup)...", command=self.pick_nup)
        self.btn_pick.pack(side="left")
        self.nup_label = ttk.Label(row, text="", foreground=GREY)
        self.nup_label.pack(side="left", padx=10)
        ttk.Label(t, text="A first build takes 30 to 60 minutes; later ones a few minutes.", foreground=GREY).pack(
            anchor="w")
        self.btn_build = ttk.Button(t, text="Build", command=self.build)
        self.btn_build.pack(anchor="w", pady=8)
        self.build_bar = ttk.Progressbar(t, maximum=1000)
        self.build_bar.pack(fill="x")
        info = ttk.Frame(t)
        info.pack(fill="x", pady=4)
        self.step_label = ttk.Label(info, text="")
        self.step_label.pack(side="left")
        self.elapsed_label = ttk.Label(info, text="", foreground=GREY)
        self.elapsed_label.pack(side="right")
        self.version_label = ttk.Label(t, text="")
        self.version_label.pack(anchor="w")
        self.result_label = ttk.Label(t, text="", wraplength=700, justify="left")
        self.result_label.pack(anchor="w", pady=6)
        self.btn_open = ttk.Button(t, text="Open folder", command=lambda: open_folder(PACKAGE.parent))

    def pick_nup(self) -> None:
        start = os.path.dirname(self.nup.get()) if self.nup.get() else str(Path.home())
        f = filedialog.askopenfilename(parent=self.root, title="Your copy of Mario Kart World", initialdir=start,
                                       filetypes=[("Game file", "*.nup"), ("All files", "*.*")])
        if f:
            self.nup.set(os.path.normpath(f))
            self.settings["nup"] = self.nup.get()
            save_settings(self.settings)
            self.refresh_nup()

    def refresh_nup(self) -> None:
        p = self.nup.get()
        if p and os.path.isfile(p):
            text = f"{os.path.basename(p)}  ({fmt_size(os.path.getsize(p))})"
        else:
            text = "No game chosen" if not p else f"Not found: {p}"
        self.nup_label.configure(text=text)
        self.nup3_label.configure(text=text)

    def tick(self) -> None:
        """The elapsed time while a build runs."""
        if self.busy and self.building:
            self.elapsed_label.configure(text="Elapsed " + fmt_duration(time.monotonic() - self.job_started))
            self.root.after(1000, self.tick)

    def build(self) -> None:
        if self.busy:
            return
        nup = self.nup.get()
        if not nup or not os.path.isfile(nup):
            messagebox.showwarning("Build", "Choose your game (.nup) first.", parent=self.root)
            return
        nup_lx = win_to_wsl(nup) if IS_WINDOWS else nup
        repo = repo_linux_path()
        if not nup_lx or not repo:
            messagebox.showerror("Build", "Linux cannot read that location (a network drive?). Copy the .nup and "
                                 "this folder to a local drive.", parent=self.root)
            return
        self.building = True
        self.btn_open.pack_forget()
        self.result_label.configure(text="", foreground="")
        self.version_label.configure(text="")
        self.build_bar["value"] = 0
        prog = BuildProgress()

        def on_line(line):
            prog.feed(line)
            self.ui(self.show_build, prog.fraction(), prog.label(), prog.version)

        def work():
            rc = self.stream(linux_command(RUN_BUILD, repo, nup_lx), on_line)
            self.ui(self.build_finished, rc, prog)
        self.start_job(work)
        self.tick()

    def show_build(self, fraction: float, label: str, version: str | None) -> None:
        self.build_bar["value"] = fraction * 1000
        self.step_label.configure(text=label + "...")
        if version:
            self.version_label.configure(text=f"Game version: {version}")

    def build_finished(self, rc: int, prog: BuildProgress) -> None:
        self.building = False
        took = fmt_duration(time.monotonic() - self.job_started)
        if rc == 0 and PACKAGE.is_file():
            self.build_bar["value"] = 1000
            self.step_label.configure(text="Done.")
            self.result_label.configure(foreground=GREEN, text=f"Package built in {took}:\n{PACKAGE}  "
                                        f"({fmt_size(PACKAGE.stat().st_size)})\nNext: step 3, install it on your PS5.")
            self.btn_open.pack(anchor="w")
            return
        step = prog.failed_step or prog.step or "start"
        where = f"\nIts log (in Linux): {prog.failed_log}" if prog.failed_log else ""
        self.step_label.configure(text="Failed.")
        # build.sh prints the last 40 lines of the failed step's log just before FAILED: they end the log pane
        self.result_label.configure(foreground=RED, text=f"The build failed at the step '{step}' (exit {rc}).{where}\n"
                                    "The last lines of its log are in the log below.")
        self.show_log(True)

    # ----- step 3: install on the PS5 -----

    def _build_tab3(self) -> None:
        t = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(t, text="3. Install on your PS5")
        ttk.Label(t, text="Your PS5 needs ShadowMountPlus and an FTP server running (for example ftpsrv, port 2121). "
                          "Close the game on the PS5 before installing.", wraplength=700, justify="left").pack(anchor="w")
        self.pkg_label = ttk.Label(t, text="", wraplength=700, justify="left")
        self.pkg_label.pack(anchor="w", pady=6)
        row = ttk.Frame(t)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="PS5 IP address:").pack(side="left")
        ttk.Entry(row, textvariable=self.host, width=18).pack(side="left", padx=4)
        ttk.Label(row, text="Port:").pack(side="left", padx=(10, 0))
        ttk.Entry(row, textvariable=self.port, width=6).pack(side="left", padx=4)
        self.btn_test = ttk.Button(row, text="Test connection", command=self.test_connection)
        self.btn_test.pack(side="left", padx=10)
        self.conn_label = ttk.Label(t, text="", wraplength=700, justify="left")
        self.conn_label.pack(anchor="w")
        ttk.Checkbutton(t, text="Upload the package (PPSA99180.ffpkg, about 1.5 GB)", variable=self.up_pkg).pack(
            anchor="w", pady=(8, 0))
        row = ttk.Frame(t)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="Upload your game (.nup, about 22 GB, about 35 minutes):",
                        variable=self.up_nup).pack(side="left")
        self.nup3_label = ttk.Label(row, text="", foreground=GREY)
        self.nup3_label.pack(side="left", padx=6)
        self.btn_pick3 = ttk.Button(row, text="Choose...", command=self.pick_nup)
        self.btn_pick3.pack(side="left")
        row = ttk.Frame(t)
        row.pack(fill="x", pady=8)
        self.btn_install = ttk.Button(row, text="Install", command=self.install)
        self.btn_install.pack(side="left")
        self.btn_cancel = ttk.Button(row, text="Cancel", command=self.cancel_upload, state="disabled")
        self.btn_cancel.pack(side="left", padx=8)
        self.file_label = ttk.Label(t, text="")
        self.file_label.pack(anchor="w")
        self.file_bar = ttk.Progressbar(t, maximum=1000)
        self.file_bar.pack(fill="x", pady=2)
        ttk.Label(t, text="All files:", foreground=GREY).pack(anchor="w")
        self.total_bar = ttk.Progressbar(t, maximum=1000)
        self.total_bar.pack(fill="x", pady=2)
        self.rate_label = ttk.Label(t, text="", foreground=GREY)
        self.rate_label.pack(anchor="w")
        self.done_label = ttk.Label(t, text="", wraplength=700, justify="left")
        self.done_label.pack(anchor="w", pady=6)
        self.uploading = False
        self.building = False

    def refresh_package(self) -> None:
        if PACKAGE.is_file():
            st = PACKAGE.stat()
            self.pkg_label.configure(foreground="", text=f"Package: {PACKAGE}\n{fmt_size(st.st_size)}, built "
                                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(st.st_mtime))}")
        else:
            self.pkg_label.configure(foreground=ORANGE, text="No package yet: build it in step 2.")

    def ps5_address(self) -> tuple[str, int] | None:
        host = self.host.get().strip()
        try:
            port = int(self.port.get().strip() or DEFAULT_PORT)
        except ValueError:
            port = -1
        if not host or not 0 < port < 65536:
            messagebox.showwarning("PS5", "Type your PS5's IP address (shown by the FTP server on the console, for "
                                   "example 192.168.1.20) and its port (2121 for ftpsrv).", parent=self.root)
            return None
        self.settings.update(ps5_host=host, ps5_port=port)
        save_settings(self.settings)
        return host, port

    def test_connection(self) -> None:
        if self.busy:
            return
        addr = self.ps5_address()
        if not addr:
            return
        self.conn_label.configure(text="Connecting...", foreground="")

        def work():
            try:
                ftp = Ps5Ftp.connect(*addr)
            except (OSError, ftplib.Error) as e:
                self.ui(self.conn_label.configure, {"foreground": RED, "text": f"No connection: {e}. Is the PS5 on, "
                        "the FTP server running, and the address right?"})
                return
            try:
                entries = ftp.listdir(HOMEBREW)
                if entries is None:
                    msg, color = f"Connected, but {HOMEBREW} does not exist: is ShadowMountPlus installed?", ORANGE
                else:
                    names = {n for n, _s, _d in entries}
                    parts = ["Connected."]
                    if "PPSA99180.ffpkg" in names:
                        size = next(s for n, s, _d in entries if n == "PPSA99180.ffpkg")
                        parts.append(f"A package is installed ({fmt_size(size or 0)}).")
                    if ftp.size(TITLE_DIR + "/eboot.bin") is not None:
                        parts.append("A folder install of the title is there (the install offers to move it aside).")
                    nups = [n for n, _s, d in (ftp.listdir(DATA_DIR) or []) if not d and n.lower().endswith(".nup")]
                    parts.append(f"Game file(s) on the console: {', '.join(nups)}." if nups else
                                 "No game file (.nup) on the console yet.")
                    free = ftp.free_space(HOMEBREW)
                    if free:
                        parts.append(f"Free space: {fmt_size(free)}.")
                    msg, color = " ".join(parts), GREEN
                self.ui(self.conn_label.configure, {"foreground": color, "text": msg})
            finally:
                ftp.close()
        self.start_job(work)

    def install(self) -> None:
        if self.busy:
            return
        addr = self.ps5_address()
        if not addr:
            return
        nup = self.nup.get()
        jobs = []
        if self.up_pkg.get():
            if not PACKAGE.is_file():
                messagebox.showwarning("Install", "There is no package yet: build it in step 2 (or untick it).",
                                       parent=self.root)
                return
            jobs.append("package")
        if self.up_nup.get():
            if not nup or not os.path.isfile(nup):
                messagebox.showwarning("Install", "Choose your game (.nup) (or untick it).", parent=self.root)
                return
            jobs.append("nup")
        if not jobs:
            return
        if not messagebox.askokcancel("Install", "Close the game on your PS5 first (if it is running).\n\nUploads can "
                                      "be cancelled and resumed later.", parent=self.root):
            return
        self.uploading = True
        self.done_label.configure(text="")
        self.start_job(self.install_work, addr, jobs, nup)

    def cancel_upload(self) -> None:
        self.cancel.set()
        self.file_label.configure(text="Stopping...")

    def install_work(self, addr, jobs, nup) -> None:
        try:
            ftp = Ps5Ftp.connect(*addr)
        except (OSError, ftplib.Error) as e:
            self.ui(self.done_label.configure, {"foreground": RED, "text": f"No connection to {addr[0]}:{addr[1]}: {e}"})
            self.uploading = False
            return
        key = f"{addr[0]}:{addr[1]}"
        try:
            files = []      # (label, local, remote, plan, offset, size)
            if "package" in jobs:
                if not self.move_folder_install(ftp):
                    return
                st = PACKAGE.stat()
                # Our earlier upload of this very package (same size and build time) may be resumed; anything else
                # there is an older package and is replaced (that is how the package is updated)
                rec = self.settings.get("package_uploads", {}).get(key, {})
                mine = rec.get("size") == st.st_size and rec.get("mtime") == int(st.st_mtime)
                plan, off = plan_upload(st.st_size, ftp.size(PKG_REMOTE), resume_ok=mine, overwrite_ok=True)
                files.append(("Package", str(PACKAGE), PKG_REMOTE, plan, off, st.st_size))
            if "nup" in jobs:
                name, size = os.path.basename(nup), os.path.getsize(nup)
                # a .nup already there with exactly this size is this game under another name (an earlier install
                # named it "Mario Kart World.nup"): kept and used as it is, not moved aside and sent again (22 GB)
                same = same_size_nup(ftp.listdir(DATA_DIR) or [], size)
                if same:
                    name = same
                if not self.move_other_nups(ftp, name, size):
                    return
                remote = f"{DATA_DIR}/{name}"
                plan, off = plan_upload(size, ftp.size(remote), resume_ok=True, overwrite_ok=False)
                if plan == "conflict":
                    self.ui(self.done_label.configure, {"foreground": RED, "text": f"{remote} is another file (larger "
                            "than yours) and was kept. Nothing was uploaded for the game."})
                    return
                files.append(("Game", nup, remote, plan, off, size))
            total = sum(size - off for _l, _p, _r, _plan, off, size in files if _plan != "skip")
            sent_before = 0
            for label, local, remote, plan, off, size in files:
                if plan == "skip":
                    self.ui(self.log, f"{label}: already there ({remote})")
                    self.ui(self.file_label.configure, {"text": f"{label}: already there"})
                    continue
                ftp.makedirs(remote.rsplit("/", 1)[0])
                if label == "Package":
                    st = PACKAGE.stat()
                    self.settings.setdefault("package_uploads", {})[key] = {"size": st.st_size,
                                                                           "mtime": int(st.st_mtime)}
                    save_settings(self.settings)
                self.ui(self.log, f"{label}: {'resuming at ' + fmt_size(off) if plan == 'resume' else 'uploading'} "
                                  f"-> {remote}")
                self.upload_one(ftp, label, local, remote, off, size, sent_before, total)
                sent_before += size - off
            self.ui(self.total_bar.configure, {"value": 1000})
            self.ui(self.done_label.configure, {"foreground": GREEN, "text": "Installed. Now restart ShadowMountPlus "
                    "(or the console), then start MKWMP from the home screen."})
            self.ui(messagebox.showinfo, "Installed", "Done. Restart ShadowMountPlus (or the console), then start "
                    "MKWMP from the home screen.\n\nIf the home screen still shows an older name or icon (a title "
                    "registered before as Port World), uninstall it in ShadowMountPlus itself (not in the PS5's "
                    "settings: that can remove saves), then rescan: it registers again with the MKWMP name and art. "
                    "ShadowMountPlus's uninstall keeps the files.")
        except Cancelled:
            self.ui(self.file_label.configure, {"text": "Cancelled."})
            self.ui(self.done_label.configure, {"foreground": ORANGE, "text": "Cancelled. Press Install again later: "
                    "it continues where it stopped."})
        except (OSError, ftplib.Error) as e:
            self.ui(self.done_label.configure, {"foreground": RED, "text": f"The upload stopped: {e}. Press Install "
                    "again to continue where it stopped."})
        finally:
            ftp.close()
            self.uploading = False

    def upload_one(self, ftp, label, local, remote, offset, size, sent_before, total) -> None:
        meter = RateMeter()
        last = [0.0]

        def on_progress(sent):
            now = time.monotonic()
            meter.add(sent, now)
            if now - last[0] < 0.25 and sent < size:      # about 4 updates a second is plenty
                return
            last[0] = now
            speed = meter.speed()
            overall = sent_before + sent - offset
            eta = fmt_duration((total - overall) / speed) if speed > 0 else "--"
            frac = sent / max(size, 1)
            self.ui(self.show_upload, f"{label}: {os.path.basename(local)}  {fmt_size(sent)} of {fmt_size(size)} "
                    f"({frac * 100:.1f} %)", frac, overall / total if total else 1,
                    f"{speed / 1e6:.1f} MB/s, about {eta} left in all")
        on_progress(offset)
        ftp.upload(local, remote, offset, on_progress, self.cancel)

    def show_upload(self, text, file_frac, total_frac, rate) -> None:
        self.file_label.configure(text=text)
        self.file_bar["value"] = file_frac * 1000
        self.total_bar["value"] = total_frac * 1000
        self.rate_label.configure(text=rate)

    def unique(self, ftp, folder: str, name: str) -> str:
        """A path in folder that is free: never rename over something."""
        path = f"{folder}/{name}"
        return path if not ftp.exists(path) else f"{folder}/{name}.{time.strftime('%Y%m%d-%H%M%S')}"

    def move_folder_install(self, ftp) -> bool:
        """A folder install of PPSA99180 registers the same title as the package: offer to move it aside (not delete).
        False: stop the install."""
        if ftp.size(TITLE_DIR + "/eboot.bin") is None:
            return True
        # ShadowMountPlus: "Avoid two copies of the same title ID within the scanned library" (its README): installing
        # the package beside the folder install is not offered
        answer = self.ask("askyesno", "Folder install found", f"An older folder install is in {TITLE_DIR} "
                          "(eboot.bin, sce_sys, sce_module). It is the same title as the package, and the console "
                          "cannot have both.\n\nMove it to "
                          f"{TITLE_DIR}/folder-install-backup/? Nothing is deleted, and your saves in mkwmp/ stay where "
                          "they are.\n\nYes: move it and install.  No: stop, change nothing.")
        if not answer:
            return False
        if answer:
            backup = TITLE_DIR + "/folder-install-backup"
            ftp.makedirs(backup)
            present = {n for n, _s, _d in (ftp.listdir(TITLE_DIR) or [])}
            for item in FOLDER_INSTALL_ITEMS:
                if item in present:
                    dst = self.unique(ftp, backup, item)
                    ftp.rename(f"{TITLE_DIR}/{item}", dst)
                    self.ui(self.log, f"moved {TITLE_DIR}/{item} -> {dst}")
        return True

    def move_other_nups(self, ftp, name: str, size: int) -> bool:
        """The title reads the one .nup in its data folder: offer to move the others into backup/."""
        others = nup_conflicts(ftp.listdir(DATA_DIR) or [], name, size)
        if not others:
            return True
        answer = self.ask("askyesnocancel", "Another game file found", f"{DATA_DIR} already has: {', '.join(others)}."
                          f"\nThe title needs exactly one game file there.\n\nMove the other one(s) to {DATA_DIR}/backup/"
                          "? Nothing is deleted.\n\nYes: move.  No: keep them (and upload yours beside them).  "
                          "Cancel: stop.")
        if answer is None:
            return False
        if answer:
            ftp.makedirs(DATA_DIR + "/backup")
            for other in others:
                dst = self.unique(ftp, DATA_DIR + "/backup", other)
                ftp.rename(f"{DATA_DIR}/{other}", dst)
                self.ui(self.log, f"moved {DATA_DIR}/{other} -> {dst}")
        return True

    # ----- the log pane -----

    def _build_log(self) -> None:
        bar = ttk.Frame(self.root)
        bar.pack(fill="x", padx=10)
        self.log_button = ttk.Button(bar, text="Show log", command=lambda: self.show_log(not self.log_shown))
        self.log_button.pack(side="left")
        self.log_frame = ttk.Frame(self.root)
        self.log_text = tk.Text(self.log_frame, height=12, wrap="none", state="disabled", font=("Consolas", 9)
                                if IS_WINDOWS else ("monospace", 9))
        sb = ttk.Scrollbar(self.log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.log_shown = False
        ttk.Frame(self.root, height=8).pack()

    def show_log(self, show: bool) -> None:
        if show and not self.log_shown:
            self.log_frame.pack(fill="both", expand=True, padx=10, pady=(4, 8))
        elif not show and self.log_shown:
            self.log_frame.pack_forget()
        self.log_shown = show
        self.log_button.configure(text="Hide log" if show else "Show log")

    def on_close(self) -> None:
        if self.busy and not messagebox.askyesno("Quit", "Something is still running. Quit anyway?\n(An upload can be "
                                                 "resumed later; a build is started again from its last finished step.)",
                                                 parent=self.root):
            return
        self.cancel.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.root.destroy()


def selftest() -> int:
    """Builds the window without showing it, runs the step-1 checks and prints them: no dialogs, no build, no FTP."""
    root = tk.Tk()
    root.withdraw()
    app = App(root)
    root.update()
    print(f"repo: {REPO} (linux path {repo_linux_path()})")
    for r in check_environment():
        print(f"  [{'ok' if r['ok'] else 'info' if r['ok'] is None else 'NO'}] {r['text']}"
              + (f"  -> action {r['action']}" if r["action"] else ""))
    print(f"package: {PACKAGE if PACKAGE.is_file() else 'none yet'}")
    print(f"settings: {settings_path()}")
    print(f"window tabs: {[app.tabs.tab(i, 'text') for i in app.tabs.tabs()]}")
    root.destroy()
    return 0


def main() -> int:
    if tk is None:
        print("This tool needs Python with tkinter (on Linux: the python3-tk package).", file=sys.stderr)
        return 1
    if "--selftest" in sys.argv:
        return selftest()
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista" if IS_WINDOWS else "clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
