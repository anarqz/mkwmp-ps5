#!/bin/bash
# One-time setup of the Linux build machine: the packages, a Python venv, and the PS5 toolchain in /tc (the payload
# SDK, PS5_Vulkan's compiler wrapper and its RADV built for the console: ps5/toolchain/setup.sh).
#
#   bash ps5/build/toolchain.sh        (root, Ubuntu 24.04: WSL on Windows, or a Linux PC; takes about an hour)
#
# It stands in for ps5/container/Dockerfile.toolchain + ps5/toolchain/run.sh where Docker is not wanted.
set -euo pipefail
REPO=${REPO:-$(cd "$(dirname "$0")/../.." && pwd)}
WORK=${WORK:-/work}
export DEBIAN_FRONTEND=noninteractive
echo "==> apt"
apt-get update -q
apt-get install -y -q --no-install-recommends \
  git curl wget unzip xz-utils rsync make nasm pkg-config bison flex file ca-certificates python3 python3-venv \
  clang lld llvm llvm-dev libclang-rt-18-dev libclang-dev libclang-cpp-dev libclc-18-dev libllvmspirvlib-18-dev \
  spirv-tools glslang-tools zlib1g-dev libzstd-dev g++ cmake ccache ninja-build lftp makefs
[ -x /opt/venv/bin/python ] || python3 -m venv /opt/venv
/opt/venv/bin/pip install -q --disable-pip-version-check lz4 numpy zstandard meson ninja mako markupsafe pyyaml packaging
export PATH=/opt/venv/bin:$PATH
echo "==> repo copy to $WORK"
mkdir -p "$WORK"
rsync -a --exclude '.git' --exclude '/port/build/' "$REPO/" "$WORK/"
# a Windows checkout may have CRLF: bash and patch need LF
find "$WORK" -type f \( -name '*.sh' -o -name '*.patch' -o -name '*.ld' \) -exec sed -i 's/\r$//' {} +
echo "==> toolchain"
mkdir -p /tc
TC=/tc bash "$WORK/ps5/toolchain/setup.sh"
echo "==> TOOLCHAIN DONE: now bash ps5/build/build.sh <your .nup>"
