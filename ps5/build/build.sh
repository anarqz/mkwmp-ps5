#!/bin/bash
# Builds the MKWMP PS5 title from your own copy of the game, with the MKWMP mod built in, and stages it.
#
#   bash ps5/build/build.sh "/path/to/Mario Kart World.nup"
#
# Run as root in the Linux build machine (WSL Ubuntu 24.04 on Windows) after ps5/build/toolchain.sh. The game version
# (1.8.0 or 1.9.0) is read from the .nup's exefs/main: the game code, the shaders and the title are made for that
# version. Then: ps5/package/make_ffpkg.sh for the package, or ps5/build/install.sh for a folder install.
#
# The tree is copied to /work (an ext4 disk: the Windows drive is ~10x slower for the ~50 000 build files); the
# generated C and shaders stay in /work/port/build between runs, and each step is redone only when its input changed.
# MKWMP comes from the mkwmp/ submodule (MKWMP_ROOT=<checkout> to build another one).
set -euo pipefail
NUP=${1:-${MKWMP_NUP:-}}
[[ -n $NUP && -f $NUP ]] || { echo "usage: build.sh <game .nup>   (your own copy of Mario Kart World 1.8.0 or 1.9.0)" >&2; exit 2; }
REPO=${REPO:-$(cd "$(dirname "$0")/../.." && pwd)}
WORK=${WORK:-/work}
MKWMP_ROOT=${MKWMP_ROOT:-$REPO/mkwmp}
[[ -f $MKWMP_ROOT/native/probe/build_builtin.py ]] || {
    echo "no MKWMP in $MKWMP_ROOT: run 'git submodule update --init' in $REPO" >&2; exit 2; }
L=${LOGS:-/root/mkwmp-build}; mkdir -p "$L"
step() { local n=$1; shift; local t=$SECONDS; echo "==> $n"; "$@" > "$L/$n.log" 2>&1 || { tail -n 40 "$L/$n.log"; echo "FAILED: $n (log $L/$n.log)"; exit 1; }; echo "    done in $((SECONDS-t)) s"; }
export DEBIAN_FRONTEND=noninteractive PATH=/opt/venv/bin:/usr/local/bin:$PATH TC=${TC:-/tc}
# the version the title reports: this repo's own tags (PortWorld-PS5's v0.* are its history, not ours)
# (a source without .git, as the builder .exe unpacks it, says it in VERSION)
MKWMP_BUILD_VERSION=$(git -c safe.directory='*' -C "$REPO" describe --tags --always --dirty --exclude 'v0.*' 2>/dev/null \
    || cat "$REPO/VERSION" 2>/dev/null || echo dev)
export MKWMP_BUILD_VERSION
export UV_PYTHON_INSTALL_DIR=/opt/uv/python UV_CACHE_DIR=/opt/uv/cache UV_PROJECT_ENVIRONMENT=/opt/uv/venv UV_LINK_MODE=copy

# The tree to /work: build outputs, the game's files and MKWMP's own build folder stay; files gone from the tree go
echo "==> sync $REPO -> $WORK"
mkdir -p "$WORK"
rsync -a --delete --exclude '/port/build/' --exclude '/port/game/' --exclude '/port/scratchpad/' --exclude '.git' \
    --exclude '/mkwmp/' "$REPO/" "$WORK/"
rsync -a --delete --exclude 'build/' --exclude '.git' "$MKWMP_ROOT/" "$WORK/mkwmp/"
find "$WORK/ps5" "$WORK/port/tools" -type f \( -name '*.sh' -o -name '*.patch' -o -name '*.ld' \) -exec sed -i 's/\r$//' {} +

step apt apt-get install -y -q --no-install-recommends glslc libshaderc-dev
command -v uv >/dev/null || step uv sh -c 'curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh'
(cd "$WORK/port" && { [ -f build/sysroot/usr/local/include/SDL3/SDL_version.h ] || step sysroot uv run tools/build/sysroot.py; })
[ -x "$TC/mkw/bin/ps5cc" ] && [ -f "$TC/mkw/deps/include/SDL3/SDL_version.h" ] || step deps bash "$WORK/ps5/toolchain/build_deps.sh"

cd "$WORK/port"
step uvsync uv sync
# The game's exefs: extracted again when the .nup is another one (another version or update)
mkdir -p game build
stamp=$(stat -c '%s %Y' "$NUP")
if [[ ! -f game/exefs/main.npdm || $(cat game/.nup-stamp 2>/dev/null) != "$stamp" ]]; then
    rm -rf game/exefs
    step exefs uv run tools/prepare/nup.py extract "$NUP" game --part exefs
    echo "$stamp" > game/.nup-stamp
fi
VERSION=$(uv run python recomp/versions.py --number game/exefs)
GEN=$(uv run python recomp/versions.py --gen-dir game/exefs)
echo "==> game version $VERSION ($GEN)"
[ -f "$GEN/layout.json" ] || step gen uv run python recomp/gen.py --exefs game/exefs --jobs "$(nproc)"
[ -f build/sm86/instructions.json ] || step spec uv run python sm86/spec/spec.py --out build/sm86 --cache scratchpad/nvidia
# The shaders come from the RomFS: extracted again for another version
if [[ $(cat build/.shaders-version 2>/dev/null) != "$VERSION" ]]; then rm -f build/shaders/index.csv build/pipeline-pairs.bin; fi
[ -f build/shaders/index.csv ] || step extract uv run python tools/shaders/extract.py --romfs "$NUP" --exefs game/exefs --out build/shaders
[ -f build/pipeline-pairs.bin ] || step pairs uv run python tools/shaders/pipeline_pairs.py --shaders build/shaders --out build/pipeline-pairs.bin
echo "$VERSION" > build/.shaders-version
step translate uv run python tools/shaders/translate.py --shaders build/shaders --out build/spirv --spec build/sm86/instructions.json --no-validate --jobs "$(nproc)"
step pack uv run python tools/shaders/pack.py --dir build/spirv

# MKWMP built in: build_builtin.py writes builtin-plugin.json and fetches mbedTLS and the CA roots into its build/
(cd "$WORK/mkwmp/native/probe" && step builtin python3 -I build_builtin.py)
step build uv run tools/build/build.py --target ps5 --gen "$GEN" --plugin "$WORK/mkwmp/native/probe"
step link bash "$WORK/ps5/toolchain/link_title.sh"
REPO=$REPO WORK=$WORK bash "$WORK/ps5/build/stage.sh"
echo "==> BUILT: Mario Kart World $VERSION, staged in $REPO/port/build/ps5-install/PPSA99180"
