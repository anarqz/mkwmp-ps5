#!/usr/bin/env bash
# Starts the PS5 toolchain container and runs ps5/toolchain/setup.sh (or the command given).
# Requirements: Colima running and the APFS image mounted at /Volumes/MKWBUILD (see ps5/container/run.sh).
#   docker build -t mkwps5-toolchain -f ps5/container/Dockerfile.toolchain ps5/container
#   ps5/toolchain/run.sh                 # the whole toolchain
#   ps5/toolchain/run.sh bash            # a shell inside
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
[[ -d /Volumes/MKWBUILD ]] || { echo "/Volumes/MKWBUILD missing (hdiutil attach /Volumes/WORK/MKWBUILD.sparsebundle)" >&2; exit 1; }
mkdir -p /Volumes/MKWBUILD/ps5tc
# (the Mesa tree has symlinks that virtiofs rejects: its working copy goes in a Docker volume)
# port/build is the phase 1 one (generated C for 1.8.0, objects) on the work drive; /out is that drive (game180/exefs)
tty=(); [[ -t 0 ]] && tty=(-it)
(( $# )) || set -- bash /work/ps5/toolchain/setup.sh
exec docker run --rm ${tty[@]+"${tty[@]}"} -v "$here:/work" -v /Volumes/MKWBUILD/ps5tc:/tc -v mkwps5-ccache:/root/.cache -v mkwps5-tcwork:/tc/projects/PS5_Vulkan/.deps/work \
    -v /Volumes/MKWBUILD/port-build:/work/port/build -v /Volumes/MKWBUILD:/out \
    mkwps5-toolchain "$@"
