#!/usr/bin/env bash
# Phase 4: links the MKW title for the PS5 with the objects from port/tools/build/build.py --target ps5.
#
#   ps5/toolchain/run.sh bash /work/ps5/toolchain/link_title.sh     (from the Mac)
#
# The recipe (GPL-3): PS5_Vulkan's CRT, its RADV recipe
# (tools/radv-link.sh: the platform layer, the memory and thread wrappers, the libc names bound to ps5_*), the
# AGC stubs, the SDK libraries with --as-needed, and a second pass that binds to 0 the weak references nobody
# defines (lld 18 leaves them in the dynamic table and PS5_Vulkan's tool takes them for imports).
# The runtime's host-function tables (sections mkw_ovr, mkw_obs, mkw_fns from HOST_OVERRIDE, HOST_OBSERVER and
# HOST_FUNCTION, core/base/host.h) are only reached through __start_/__stop_: with --gc-sections and lld's default the
# link dropped them whole without a warning (checked with llvm-objdump -h: 0 mkw_* sections in mkw.elf). -z nostart-stop-gc and
# mkw-sections.ld (KEEP, inside the data segment after .data) keep them where PS5_Vulkan's converter accepts them.
# While the platform layer and the SDL pieces are missing (docs/PHASE4_DESIGN.md, steps 2 and 3), the link fails: the script
# leaves the list of undefined symbols, grouped, in $out/undefined.txt, which is the work list for those steps.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
TC=${TC:-/tc}
sdk=$TC/deps/ps5-payload-sdk vulkan=$TC/projects/PS5_Vulkan deps=$TC/mkw/deps
obj=${OBJ:-/work/port/build/obj-ps5} out=${OUT:-/work/port/build/ps5}
archive=${RADV_ARCHIVE:-$vulkan/.deps/native/radv-release/lib/libvulkan_radeon.ps5.a}
export PS5_PAYLOAD_SDK=$sdk PS5_CLANG=${PS5_CLANG:-$(command -v clang-18 || command -v clang)}
for f in "$obj/objects.txt" "$archive" "$sdk/bin/prospero-lld" "$vulkan/tools/radv-link.sh" "$vulkan/build/host/ps5-native-tool" \
        "$deps/lib/libzstd.a" "$deps/lib/libopus.a" "$deps/lib/libvpx.a"; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 2; }
done
mkdir -p "$out/obj" "$out/stubs"
cc() { sh "$vulkan/tooling/prospero-clang18" "$@"; }
native=$vulkan/tooling/native
cc -std=c++20 -O2 -fno-exceptions -fno-rtti -c "$native/app_crt.cpp" -o "$out/obj/app_crt.o"
stub() {   # RADV calls AGC, which the SDK has no stubs for: these name its imports
    cc -std=c11 -O2 -fPIC -c "$vulkan/$2" -o "$out/obj/$1_stub.o"
    "$sdk/bin/prospero-lld" --shared -soname "$1.prx" -o "$out/stubs/$1.so" "$out/obj/$1_stub.o"
}
stub libSceAgc vendor/ps5/sdk/stubs/agc_canary_link_stub.c
stub libSceAgcDriver vendor/ps5/sdk/stubs/agc_driver_canary_link_stub.c
# shellcheck source=/dev/null
source "$vulkan/tools/radv-link.sh"
radv_link_recipe "$vulkan" "$sdk" "$archive" || exit 2

link() {
    "$sdk/bin/prospero-lld" "${radv_linker_script[@]}" -T /work/ps5/toolchain/mkw-sections.ld --eh-frame-hdr "${radv_link_flags[@]}" --wrap=ps5p_allocate_direct --wrap=radv_ps5_memory_alloc --wrap=radv_ps5_memory_free --wrap=ps5_heap_malloc --wrap=ps5_heap_calloc --wrap=ps5_heap_realloc --wrap=ps5_heap_memalign --wrap=ps5_heap_free "$@" \
        --version-script "$native/app-symbols.map" --exclude-libs=ALL --gc-sections -z nostart-stop-gc --error-limit=0 \
        -e _start -Map="$out/mkw.map" -o "$out/mkw.elf" \
        "$out/obj/app_crt.o" @"$obj/objects.txt" \
        "$deps/lib/libvpx.a" "$deps/lib/libopus.a" "$deps/lib/libzstd.a" \
        "$out/stubs/libSceAgc.so" "$out/stubs/libSceAgcDriver.so" \
        "${radv_link_inputs[@]}" \
        --as-needed "$sdk"/target/lib/*.so
}
start=$SECONDS
if ! link > "$out/link.log" 2>&1; then
    # "undefined symbol: X" and below it ">>> referenced by file.o:(function)": symbol, number of references, first object
    awk '/undefined symbol: /{ if (s) print s "\t" n "\t" f; s=$NF; n=0; f="" }
         /referenced by/ && s { n++; if (f == "") { f=$4; sub(/.*\/obj-ps5\//, "", f) } }
         END { if (s) print s "\t" n "\t" f }' "$out/link.log" | sort > "$out/undefined.txt"
    echo "link: $(wc -l < "$out/undefined.txt") undefined symbols (list: $out/undefined.txt; log: $out/link.log)"
    grep -v "undefined symbol\|>>>" "$out/link.log" | grep -m5 "error:" || true
    exit 1
fi
# The weak references nothing exports, bound to 0, and another pass
for library in "$sdk"/target/lib/*.so "$out/stubs/libSceAgc.so" "$out/stubs/libSceAgcDriver.so"; do
    case ${library##*/} in libkernel_sys.so | libScePosixForWebKit.so) continue ;; esac
    "$sdk/bin/llvm-nm" -D --defined-only "$library" 2> /dev/null | awk '{ print $NF }'
done | sort -u > "$out/exported.txt"
"$sdk/bin/llvm-nm" -D --undefined-only "$out/mkw.elf" | awk '$1 == "w" || $1 == "v" { sub(/@.*/, "", $2); print $2 }' |
    sort -u | comm -23 - "$out/exported.txt" | sed 's/.*/--defsym=&=0/' > "$out/weak.rsp"
[[ ! -s $out/weak.rsp ]] || link @"$out/weak.rsp" > "$out/link.log" 2>&1
null_imports=$(comm -23 <("$sdk/bin/llvm-nm" -D --undefined-only "$out/mkw.elf" | awk '$1 == "U" { sub(/@.*/, "", $2); print $2 }' |
    sort -u) "$out/exported.txt")
[[ -z $null_imports ]] || { echo "imports that no module available to a title exports: ${null_imports//$'\n'/ }" >&2; exit 1; }
# The host-function tables, present in the executable and not empty (the runtime declares them weak: if they were lost, the title
# would start with no overrides at all and no error)
for section in mkw_ovr mkw_obs mkw_fns; do
    llvm-objdump-18 -h "$out/mkw.elf" 2> /dev/null | awk -v s="$section" '$2 == s && $3 !~ /^0+$/ { f = 1 } END { exit !f }' ||
        { echo "section $section missing (or empty) in $out/mkw.elf: mkw-sections.ld was not applied" >&2; exit 1; }
done
echo "linked: $(( $(stat -c %s "$out/mkw.elf") >> 20 )) MB in $(( SECONDS - start )) s, $(wc -l < "$out/weak.rsp") weak refs bound to 0"
"$vulkan/build/host/ps5-native-tool" link --in "$out/mkw.elf" --out "$out/eboot.elf" --stub-dir "$sdk/target/lib" \
    --stub "$out/stubs/libSceAgc.so" --stub "$out/stubs/libSceAgcDriver.so" --module-sdk 0x02000009 \
    --companion-sdk 0x08050001 --file-name eboot.elf
"$vulkan/build/host/ps5-native-tool" self --sign --in "$out/eboot.elf" --out "$out/eboot.bin" --magic 0x1D3D154F
"$vulkan/build/host/ps5-native-tool" self --inspect --file "$out/eboot.bin" > /dev/null
# The title folder: eboot.bin, sce_sys/param.json (ps5/sce_sys) and PS5_Vulkan's
# libc in sce_module/, verified against its checksum. The game data does not go here: it goes to the USB drive (runtime/platform/ps5_sys.c
# ps5_boot, docs/PHASE5_TEST.md).
param=/work/ps5/sce_sys/param.json
title_id=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["titleId"])' "$param")
app=$out/title/$title_id
rm -rf "$app" && mkdir -p "$app/sce_sys" "$app/sce_module"
cp "$out/eboot.bin" "$app/eboot.bin"
cp "$param" "$app/sce_sys/param.json"
cp /work/ps5/sce_sys/icon0.png "$app/sce_sys/icon0.png"   # our own 512x512 (logo), as the titles ShadowMountPlus mounts carry
cp /work/ps5/sce_sys/pic0.png "$app/sce_sys/pic0.png"     # (Kart World) 1920x1080: the home screen's background, MKWMP's art
(cd "$vulkan/runtime" && sha256sum --check --strict --quiet libc.prx.sha256)
cp "$vulkan/runtime/libc.prx" "$app/sce_module/libc.prx"
echo "title: $app ($(du -sm "$app" | cut -f1) MB: eboot.bin, sce_sys/param.json, sce_module/libc.prx)"
