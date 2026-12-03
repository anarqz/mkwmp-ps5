#!/bin/bash
# Links the title with a different RADV library (e.g. P27's) and ALWAYS puts the default library back afterwards
# (the reference one, sha256 e86c5dcd…), even if the link fails. Inside the toolchain container:
#   ps5/toolchain/run.sh bash /work/ps5/toolchain/link_with_radv.sh libvulkan_radeon.ps5.a.p27b
set -u
L=/out/ps5tc/projects/PS5_Vulkan/.deps/native/radv-release/lib
alt=${1:?name of the alternative library in $L}
[ -f "$L/$alt" ] || { echo "$L/$alt does not exist" >&2; exit 2; }
restore() { cp "$L/libvulkan_radeon.ps5.a.orig-p27" "$L/libvulkan_radeon.ps5.a"; echo "default library restored: $(sha256sum "$L/libvulkan_radeon.ps5.a" | cut -c1-16)"; }
trap restore EXIT
cp "$L/$alt" "$L/libvulkan_radeon.ps5.a"
bash /work/ps5/toolchain/link_title.sh 2>&1 | tail -3
