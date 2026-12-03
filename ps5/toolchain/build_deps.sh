#!/usr/bin/env bash
# Phase 4: the third-party libraries the runtime links, built for the PS5, and the compiler wrappers
# that they and port/tools/build/build.py --target ps5 use.
#
#   ps5/toolchain/run.sh bash /work/ps5/toolchain/build_deps.sh      (from the Mac; output in /tc/mkw/deps)
#
# The same versions as the PC player build (port/tools/build/sysroot.py): full zstd 1.5.7 (the
# runtime also compresses: the pipeline cache), the xxHash 0.8.3 header; Opus 1.5.2 (Linux uses the
# system one) and libvpx 1.14.1 (Linux: the system's libvpx 6; here, with its x86 assembly so video decoding does not run in C).
# The compiler is PS5_Vulkan's wrapper (tooling/prospero-clang18: target x86_64-sie-ps5, -fno-plt,
# -femulated-tls, IEEE denormals), for the whole title.
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
TC=${TC:-/tc}
sdk=$TC/deps/ps5-payload-sdk vulkan=$TC/projects/PS5_Vulkan
out=$TC/mkw/deps bin=$TC/mkw/bin dl=$TC/deps/downloads work=$TC/mkw/deps-build
mkdir -p "$out/include" "$out/lib" "$bin" "$dl" "$work"
FLAGS="-O2 -march=znver2 -fno-omit-frame-pointer -ffunction-sections -fdata-sections"

# Wrappers: an executable (make, cmake and ninja need a path, not "sh script"); C++ with clang++ as the compiler
for pair in ps5cc:clang ps5cxx:clang++; do
    name=${pair%%:*} drv=${pair#*:}
    cat > "$bin/$name" <<EOF
#!/bin/sh
PS5_PAYLOAD_SDK=$sdk PS5_CLANG=\${PS5_CLANG:-\$(command -v $drv-18 || command -v $drv)} exec sh $vulkan/tooling/prospero-clang18 "\$@"
EOF
    chmod +x "$bin/$name"
done
export PATH="$bin:$sdk/bin:$PATH"   # prospero-lld: the one the PS5 target's driver looks for

fetch() {   # url sha256 name: whole or nothing
    local f="$dl/$3"
    [[ -f $f ]] || { curl -fsSL --retry 5 --retry-all-errors --proto '=https' -o "$f.part" "$1" && mv "$f.part" "$f"; }
    echo "$2  $f" | sha256sum -c --quiet || { rm -f "$f"; echo "checksum mismatch: $1" >&2; exit 1; }
    printf '%s' "$f"
}
done_tag() { [[ -f $out/.$1 && $(< "$out/.$1") == "$2" ]]; }

if ! done_tag xxhash 0.8.3; then
    cp "$(fetch https://raw.githubusercontent.com/Cyan4973/xxHash/v0.8.3/xxhash.h \
        17973c0dc49d9854ca26caa191f0e12f7a424b68858d9a78de3860d959d85e4b xxhash-0.8.3.h)" "$out/include/xxhash.h"
    echo 0.8.3 > "$out/.xxhash"
fi

if ! done_tag zstd 1.5.7; then
    a=$(fetch https://github.com/facebook/zstd/releases/download/v1.5.7/zstd-1.5.7.tar.gz \
        eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3 zstd-1.5.7.tar.gz)
    rm -rf "$work/zstd" && mkdir "$work/zstd" && tar -xzf "$a" -C "$work/zstd" --strip-components=1
    make -C "$work/zstd/lib" -j"$(nproc)" libzstd.a CC=ps5cc AR="$sdk/bin/llvm-ar" ZSTD_LEGACY_SUPPORT=0 \
        MOREFLAGS="$FLAGS -DZSTD_NO_TRACE" > "$work/zstd.log" 2>&1 || { tail -20 "$work/zstd.log" >&2; exit 1; }
    cp "$work/zstd/lib/libzstd.a" "$out/lib/"
    cp "$work/zstd/lib/zstd.h" "$work/zstd/lib/zstd_errors.h" "$out/include/"
    echo 1.5.7 > "$out/.zstd"
    echo "zstd 1.5.7"
fi

cmake_lib() {   # name source_dir options...: static, no programs; CMake's checks do not link executables
    local name=$1 src=$2
    shift 2
    cmake -S "$src" -B "$work/$name-build" -G Ninja -DCMAKE_SYSTEM_NAME=Generic -DCMAKE_SYSTEM_PROCESSOR=x86_64 \
        -DCMAKE_C_COMPILER=ps5cc -DCMAKE_AR="$sdk/bin/llvm-ar" -DCMAKE_RANLIB="$sdk/bin/llvm-ranlib" \
        -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="$FLAGS" \
        -DCMAKE_C_FLAGS_RELEASE="-DNDEBUG" -DBUILD_SHARED_LIBS=OFF -DCMAKE_INSTALL_PREFIX="$out" "$@" \
        > "$work/$name.log" 2>&1 &&
        cmake --build "$work/$name-build" --target install >> "$work/$name.log" 2>&1 ||
        { tail -30 "$work/$name.log" >&2; exit 1; }
}

if ! done_tag opus 1.5.2; then
    a=$(fetch https://downloads.xiph.org/releases/opus/opus-1.5.2.tar.gz \
        65c1d2f78b9f2fb20082c38cbe47c951ad5839345876e46941612ee87f9a7ce1 opus-1.5.2.tar.gz)
    rm -rf "$work/opus" && mkdir "$work/opus" && tar -xzf "$a" -C "$work/opus" --strip-components=1
    # Zen 2 has AVX2: no runtime detection (cpuid does exist, but it is not needed)
    cmake_lib opus "$work/opus" -DOPUS_BUILD_PROGRAMS=OFF -DOPUS_BUILD_TESTING=OFF -DOPUS_INSTALL_PKG_CONFIG_MODULE=OFF \
        -DOPUS_INSTALL_CMAKE_CONFIG_MODULE=OFF -DOPUS_X86_PRESUME_AVX2=ON -DOPUS_DISABLE_INTRINSICS=OFF
    echo 1.5.2 > "$out/.opus"
    echo "opus 1.5.2"
fi

if ! done_tag vpx 1.14.1; then
    a=$(fetch https://github.com/webmproject/libvpx/archive/refs/tags/v1.14.1.tar.gz \
        901747254d80a7937c933d03bd7c5d41e8e6c883e0665fadcb172542167c7977 libvpx-1.14.1.tar.gz)
    rm -rf "$work/vpx" "$work/vpx-build" && mkdir "$work/vpx" "$work/vpx-build"
    tar -xzf "$a" -C "$work/vpx" --strip-components=1
    # x86_64-linux-gcc: the console's System V ABI; nasm for its assembly. No CPU detection (fixed Zen 2).
    (cd "$work/vpx-build" && CC=ps5cc CXX=ps5cxx AR="$sdk/bin/llvm-ar" LD="$sdk/bin/prospero-clang" AS=nasm STRIP="$sdk/bin/llvm-strip" \
        CFLAGS="$FLAGS" CXXFLAGS="$FLAGS" "$work/vpx/configure" --target=x86_64-linux-gcc --prefix="$out" \
        --disable-examples --disable-tools --disable-docs --disable-unit-tests --disable-install-bins \
        --disable-runtime-cpu-detect --disable-avx512 --enable-vp8 --enable-vp9 --enable-static --disable-shared \
        --enable-pic --disable-multithread --disable-webm-io --disable-libyuv > "$work/vpx.log" 2>&1 &&
        make -j"$(nproc)" >> "$work/vpx.log" 2>&1 && make install >> "$work/vpx.log" 2>&1) ||
        { tail -30 "$work/vpx.log" >&2; exit 1; }
    echo 1.14.1 > "$out/.vpx"
    echo "libvpx 1.14.1"
fi

# SDL3's headers, the same release the Linux build compiles against (port/tools/build/sysroot.py builds it into
# port/build/sysroot): input.c, input_sdl.c, switch2.c, audio_mixer.c and settings_tabs.cpp build unchanged on the console
# over runtime/platform/sdl_ps5.c, the part of SDL3 they call. Headers only (zlib licence, LICENSE.txt beside them).
sdl=/work/port/build/sysroot/usr/local/include/SDL3
if [[ -f $sdl/SDL_version.h ]]; then
    rm -rf "$out/include/SDL3" && cp -r "$sdl" "$out/include/SDL3"
    cp /work/port/build/sysroot/usr/local/share/licenses/SDL3/LICENSE.txt "$out/include/SDL3/" 2>/dev/null || true
    echo "SDL3 headers $(awk '/define SDL_(MAJOR|MINOR|MICRO)_VERSION/ {printf "%s.", $3}' "$sdl/SDL_version.h" | sed 's/\.$//')"
elif [[ ! -f $out/include/SDL3/SDL_version.h ]]; then
    echo "SDL3 headers missing: generate the Linux sysroot first (port/tools/build/sysroot.py)" >&2
    exit 1
fi

printf 'deps: %s\n' "$(cd "$out/lib" && ls *.a | tr '\n' ' ')"
