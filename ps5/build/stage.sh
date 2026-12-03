#!/bin/bash
# Lays out what build.sh made as the console's folder install, in port/build/ps5-install/PPSA99180 of the repo:
#   PPSA99180/{eboot.bin,sce_sys/,sce_module/}   the title, which ShadowMountPlus registers
#   PPSA99180/mkwmp/                              exefs/, spirv/, mods/, pipeline-pairs.bin, mkwmp.ini (the data folder)
# The .nup is not copied (about 22 GB): install.sh uploads it from where it is. ps5/package/make_ffpkg.sh reads this.
set -euo pipefail
REPO=${REPO:?} WORK=${WORK:-/work}
OUT=$REPO/port/build/ps5-install/PPSA99180
B=$WORK/port/build
mkdir -p "$OUT/mkwmp/profile" "$OUT/mkwmp/logs"
rsync -a --delete "$B/ps5/title/PPSA99180/" "$OUT/" --exclude mkwmp
# the shaders as shaders.pack alone (every program's SPIR-V and reflection: gfx_shader_pack.c), not the ~46 000 loose
# files beside it: copying those to the Windows drive took ~10 minutes a build, and nothing reads them when the pack is
# there. The pack counts only while its folder is not newer than it: stamped last.
mkdir -p "$OUT/mkwmp/spirv"
find "$OUT/mkwmp/spirv" -mindepth 1 -not -name 'shaders.pack' -not -name '*.tsv' -delete
cp "$B/spirv/shaders.pack" "$OUT/mkwmp/spirv/"
cp "$B"/spirv/*.tsv "$OUT/mkwmp/spirv/" 2>/dev/null || true
touch "$OUT/mkwmp/spirv/shaders.pack"
rsync -a --delete "$WORK/port/game/exefs/" "$OUT/mkwmp/exefs/"
cp "$B/pipeline-pairs.bin" "$OUT/mkwmp/"
# the built-in MKWMP mod's texts (its pages read mods/mkwmp/i18n/<lang>.json from the data folder)
mkdir -p "$OUT/mkwmp/mods/mkwmp"
rsync -a --delete --include '*.json' --exclude '*' "$WORK/mkwmp/native/probe/i18n/" "$OUT/mkwmp/mods/mkwmp/i18n/"
[ -f "$OUT/mkwmp/mkwmp.ini" ] || { tr -d '\r' < "$WORK/ps5/mkwmp.ini.ps5" > "$OUT/mkwmp/mkwmp.ini"; }
du -sh "$OUT" "$OUT/eboot.bin" "$OUT/mkwmp/spirv" "$OUT/mkwmp/exefs"
sha256sum "$OUT/eboot.bin"
