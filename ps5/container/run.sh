#!/bin/bash
# Runs a command inside the build environment with the project mounted at /work.
# Usage: ps5/container/run.sh <command...>      (no command: a shell)
# First time: docker build -t mkwps5-build ps5/container
#
# Outputs on an APFS volume: the external drive is exFAT (FSKit) and, seen from the VM through virtiofs, fails to create and
# rewrite files (curl -o, a cat right after creating one). The folders the port writes (port/build,
# port/scratchpad) are mounted from /Volumes/MKWBUILD, a sparse APFS image stored on the external drive itself
# (/Volumes/WORK/MKWBUILD.sparsebundle). To mount it: hdiutil attach /Volumes/WORK/MKWBUILD.sparsebundle -nobrowse
# Colima must start with: colima start --cpu 6 --memory 12 --mount /Volumes/WORK:w --mount /Volumes/MKWBUILD:w
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT=/Volumes/MKWBUILD
[ -d "$OUT" ] || { echo "$OUT missing: hdiutil attach /Volumes/WORK/MKWBUILD.sparsebundle -nobrowse" >&2; exit 1; }
mkdir -p "$OUT/port-build" "$OUT/port-scratchpad" "$ROOT/port/build" "$ROOT/port/scratchpad"
docker volume inspect mkwps5-uv >/dev/null 2>&1 || docker volume create mkwps5-uv >/dev/null
# The x86-64 sysroot (Steam Runtime "sniper") has symlinks with absolute targets (/lib/...): macOS virtiofs does not allow
# creating or following them. It lives in a Docker volume (the VM's Linux filesystem); these are tools, not game data.
docker volume inspect mkwps5-sysroot >/dev/null 2>&1 || docker volume create mkwps5-sysroot >/dev/null
exec docker run --rm -i $( [ -t 0 ] && echo -t ) \
    -v "$ROOT:/work" -v "$OUT/port-build:/work/port/build" -v "$OUT/port-scratchpad:/work/port/scratchpad" \
    -v "$OUT:/out" -v mkwps5-uv:/opt/uv -v mkwps5-sysroot:/work/port/build/sysroot \
    -w /work/port mkwps5-build "${@:-bash}"
