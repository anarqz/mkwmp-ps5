#!/usr/bin/env bash
# Phase 3: the PS5 toolchain, in the mkwps5-toolchain container (ps5/container/Dockerfile.toolchain).
#
#   ps5/toolchain/run.sh            (from the Mac: starts the container and runs this script)
#
# Builds, each piece at a revision already tested on the console (GPL-3):
#   PS5_Vulkan       the link recipe, the tool that makes the console executable, libc.prx and its sample title
#   PS5_Mesa         RADV for the console (tools/build-radv.sh release)
#   PS5_PayloadSDK   the SDK the title is compiled with (prospero-clang/lld, sysroot)
#   Vulkan-Headers, SPIRV-Headers, VMA
# Everything ends up in $TC (default /tc, the APFS image /Volumes/MKWBUILD/ps5tc). A second pass only does what is missing.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

VULKAN_REV=7f492b4c6f67a4e8c8c67a4272cfeef22abea9cc
MESA_REV=0f86253f674c425052948eb3cb116c81e646a734
SDK_REV=55a2de04e3364f0a6c8d6c337dc95436cf091ef0
VK_HEADERS=v1.4.345 SPIRV_HEADERS=vulkan-sdk-1.4.341.0 VMA=v3.3.0

TC=${TC:-/tc}
projects=$TC/projects logs=$TC/logs deps=$TC/deps
mkdir -p "$projects" "$logs" "$deps/downloads"

die() { printf '\nsetup: %s\n' "$*" >&2; exit 1; }
step() { printf '\n==> %s\n' "$*"; }
run() {   # name command...: quiet while it works; the end of its log if it fails
    local log="$logs/$1.log" start=$SECONDS
    shift
    "$@" > "$log" 2>&1 || { tail -n 40 "$log" >&2; die "that step failed; full log: $log"; }
    printf '    done in %s s\n' "$(( SECONDS - start ))"
}
project() {   # name revision [clone options]
    local name=$1 revision=$2 path="$projects/$1"
    shift 2
    [[ -d $path/.git ]] || git clone -q "$@" "https://github.com/mihawk-99/$name.git" "$path"
    git -C "$path" cat-file -e "$revision^{commit}" 2> /dev/null || git -C "$path" fetch -q origin
    git -C "$path" cat-file -e "$revision^{commit}" 2> /dev/null || die "$path does not have $revision"
    [[ " $* " == *" --no-checkout "* ]] || git -C "$path" checkout -q --detach "$revision"
    printf '    %s: %s\n' "$name" "${revision:0:11}"
}

step "this machine"
printf '    %s, clang %s, %s cores, %s\n' "$(uname -m)" "$(clang --version | sed -n 's/.*version \([0-9.]*\).*/\1/p' | head -1)" \
    "$(nproc)" "$(awk '/MemTotal/ { printf "%.0f GB", $2 / 1048576 }' /proc/meminfo)"

step "projects"
project PS5_Vulkan "$VULKAN_REV"
project PS5_Mesa "$MESA_REV" --no-checkout
project PS5_PayloadSDK "$SDK_REV" --no-checkout
export PS5_PAYLOAD_SDK_FORK="$projects/PS5_PayloadSDK" PS5_MESA_FORK="$projects/PS5_Mesa"
vulkan="$projects/PS5_Vulkan"

step "PS5_Vulkan: its payload SDK"
(cd "$vulkan" && run vulkan-sdk bash tools/setup-native-dependencies.sh)

step "PS5_Vulkan: ps5-native-tool and libc.prx (make; its sample title is for the ps5vk driver and needs the PS5 OpenGL SDK: not used)"
(cd "$vulkan" && make > "$logs/vulkan-make.log" 2>&1) || true
[[ -x $vulkan/build/host/ps5-native-tool && -f $vulkan/runtime/libc.prx ]] ||
    { tail -n 30 "$logs/vulkan-make.log" >&2; die "PS5_Vulkan's make did not build them; log: $logs/vulkan-make.log"; }

step "RADV for the console, PS5 Mesa ${MESA_REV:0:11} (the long step)"
(cd "$vulkan" && PS5_MESA_REVISION=$MESA_REV run radv bash tools/build-radv.sh release)
archive="$vulkan/.deps/native/radv-release/lib/libvulkan_radeon.ps5.a"
[[ -f $archive ]] || die "no RADV archive at $archive"
printf '    %s (%s)\n' "$archive" "$(du -h "$archive" | cut -f1)"

step "the title's payload SDK, ${SDK_REV:0:11}"
sdk="$deps/ps5-payload-sdk"
if [[ $(cat "$sdk/.ps5-sdk-revision" 2> /dev/null) != "$SDK_REV" ]]; then
    tree=$(mktemp -d)
    git -C "$projects/PS5_PayloadSDK" archive "$SDK_REV" | tar -x -C "$tree"
    run sdk bash "$tree/platform/tools/setup-sdk.sh" "$sdk" "$SDK_REV" "$deps/downloads"
    rm -rf -- "$tree"
fi
[[ -x $sdk/bin/prospero-lld ]] || die "the payload SDK in $sdk is incomplete"

step "Vulkan, SPIR-V and VMA headers"
headers() {   # repository tag name
    local to="$deps/cpm/$3/$2"
    [[ -d $to/include ]] && return
    curl -fsSL --retry 5 --retry-all-errors --proto '=https' -o "$deps/downloads/$3-$2.tar.gz" \
        "https://github.com/$1/archive/refs/tags/$2.tar.gz"
    mkdir -p "$to"
    tar -xzf "$deps/downloads/$3-$2.tar.gz" -C "$to" --strip-components=1
}
headers KhronosGroup/Vulkan-Headers "$VK_HEADERS" vulkanheaders
headers KhronosGroup/SPIRV-Headers "$SPIRV_HEADERS" spirv-headers
headers GPUOpen-LibrariesAndSDKs/VulkanMemoryAllocator "$VMA" vulkanmemoryallocator

step "RADV test title (PPSA99014): end-to-end toolchain test"
# PS5_Vulkan's script leaves RADV's ~5,700 weak references that nobody defines in the dynamic table, and its tool
# takes them for imports ("no public SDK stub exports required symbol radv_EnumeratePhysicalDevices"). It is built
# with a copy that binds them to 0 and links again. Needs the x86-64 builtins from
# compiler-rt (Dockerfile.toolchain) and the Mesa headers (its exported tree in .deps/work/radv-src).
python3 /work/ps5/toolchain/radv_title_weak.py "$vulkan/tools/build-radv-title.sh" "$vulkan/tools/.mkw-radv-title.sh"
(cd "$vulkan" && PS5_MESA_FORK="$vulkan/.deps/work/radv-src" RADV_ARCHIVE="$archive" \
    run radv-title bash tools/.mkw-radv-title.sh)
[[ -f $vulkan/dist/PPSA99014/eboot.bin ]] || die "dist/PPSA99014/eboot.bin was not generated"
printf '    %s\n' "$(grep -E 'weak refs bound|eboot.bin' "$logs/radv-title.log" | tr '\n' ' ')"

step "done"
printf 'PS5_PAYLOAD_SDK=%s\nPS5_VULKAN=%s\nRADV=%s\n' "$sdk" "$vulkan" "$archive" | tee "$TC/env.txt"
