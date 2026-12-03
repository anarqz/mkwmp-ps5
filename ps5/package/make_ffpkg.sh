#!/bin/bash
# (MKWMP) The MKWMP package: one UFS2 image (.ffpkg) that ShadowMountPlus mounts as the title (/app0), with the
# title, the game code built from the player's own copy, the translated shaders, the mod's files and the player settings,
# but not the game itself: the player's .nup goes beside it, in the data folder the title reads and writes
# (<homebrew>/PPSA99180/mkwmp/, port/runtime/platform/ps5_sys.c ps5_boot: the .nup there, whatever its name).
#
# Made from the player's own copy of the game: for them only, never shared.
#
# Run in the WSL build distro (root) after a title build (port/build/ps5-install/wsl_rebuild_title.sh or wsl_stage2.sh
# + wsl_stage_out.sh), which leaves the staged install in port/build/ps5-install/PPSA99180:
#   bash ps5/package/make_ffpkg.sh [OUT.ffpkg]   (default port/build/ps5-install/package/PPSA99180.ffpkg)
set -euo pipefail
REPO=${REPO:-$(cd "$(dirname "$0")/../.." && pwd)}   # REPO=...: run from a copy (CRLF stripped) elsewhere
STAGE=$REPO/port/build/ps5-install/PPSA99180
OUT=${1:-$REPO/port/build/ps5-install/package/PPSA99180.ffpkg}
TMP=${PKG_TMP:-/root/ffpkg-root}

for f in "$STAGE/eboot.bin" "$STAGE/sce_sys/param.json" "$STAGE/mkwmp/exefs/main.npdm" "$STAGE/mkwmp/pipeline-pairs.bin"; do
    [[ -e $f ]] || { echo "missing: $f (build and stage the title first)" >&2; exit 2; }
done
command -v makefs >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -q makefs >/dev/null

# The image's tree, as ps5_boot reads a package: the title at its root, exefs/ and spirv/ beside it (MKWMP_EXEFS,
# MKWMP_SPIRV), mkwmp.ini (seeds a missing one), pipeline-pairs.bin and mods/ (copied into the data folder)
rm -rf "$TMP" && mkdir -p "$TMP"
cp -a "$STAGE/eboot.bin" "$STAGE/sce_sys" "$STAGE/sce_module" "$TMP/"
cp -a "$STAGE/mkwmp/mods" "$STAGE/mkwmp/pipeline-pairs.bin" "$TMP/"
# The game code and the shaders from the build tree itself when it is there (/work: copying 46 000 shader files off the
# Windows drive took ~10 min), else from the staged install
WORK=${WORK:-/work/port}
EXEFS=$WORK/game/exefs; [[ -f $EXEFS/main.npdm ]] || EXEFS=$STAGE/mkwmp/exefs
SPIRV=$WORK/build/spirv; [[ -f $SPIRV/shaders.pack ]] || SPIRV=$STAGE/mkwmp/spirv
cp -a "$EXEFS" "$TMP/exefs"
# The shaders as shaders.pack alone (every program's .spv, .res.json and .cs.spv: gfx_shader_pack.c), not the 46 000
# loose files too: the image stays under 2 GiB, past which this makefs (Debian's 20190105) fails writing ("Invalid
# argument" at any file it reaches there). The pack counts only while its folder was not written after it: it is
# stamped last.
mkdir -p "$TMP/spirv"
cp -a "$SPIRV/shaders.pack" "$TMP/spirv/"
cp -a "$SPIRV"/*.tsv "$TMP/spirv/" 2>/dev/null || true
touch "$TMP/spirv/shaders.pack"
cp "$REPO/ps5/mkwmp.ini.ps5" "$TMP/mkwmp.ini"
sed -i 's/\r$//' "$TMP/mkwmp.ini"

# UFS2 (the format ShadowMountPlus mounts an .ffpkg as; checked below), read-only use:
# 15 % free room (with none, makefs sized the image too small for 46 000 small files and a large shaders.pack and failed
# writing past its end), 32 KiB blocks
mkdir -p "$(dirname "$OUT")"
rm -f "$OUT"
# made on the Linux side, then moved: makefs writing straight to a Windows drive (/mnt/c) failed mid-file with EINVAL
IMG=${PKG_IMG:-/root/PPSA99180.ffpkg.tmp}
rm -f "$IMG"
makefs -t ffs -o version=2,bsize=32768,fsize=4096,optimization=space,minfree=0 -b 15% -f 10% "$IMG" "$TMP"
mv "$IMG" "$OUT"
# UFS2's superblock: this makefs writes it at 8192, PortWorld-PS5's builder at 65536; ShadowMountPlus mounts either
# (this package ran on the console, 2026-12-03)
python3 - "$OUT" <<'EOF'
import struct, sys
with open(sys.argv[1], "rb") as f:
    found = []
    for at in (8192, 65536):
        f.seek(at + 1372)
        if struct.unpack("<I", f.read(4))[0] == 0x19540119:
            found.append(at)
print("UFS2 superblock at", found[0] if found else "NONE: not a UFS2 image, something went wrong")
sys.exit(0 if found else 1)
EOF
rm -rf "$TMP"
ls -la "$OUT"
sha256sum "$OUT"
