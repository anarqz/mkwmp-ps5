#!/usr/bin/env bash
# Phase 5: prepares on a USB drive (mounted on the Mac) what the title reads on the console (runtime/platform/ps5_sys.c,
# ps5_boot): the <USB>/mkwps5/ folder with exefs/, the .nup, spirv/ and a first-test portworld.ini; and, next to it,
# <USB>/mkwps5-title/PPSA99180/ (eboot.bin, sce_sys, sce_module) to install it. Nothing is written to the Mac's drive
# or to the console. Copies only what is missing or has changed (rsync).
#
#   ps5/toolchain/usb_prepare.sh /Volumes/<USB>
#
# On the console the USB drive shows up as /mnt/usb<N>; the title looks in /mnt/usb0..7/mkwps5. USB format: exFAT.
set -euo pipefail
usb=${1:?usage: usb_prepare.sh /Volumes/<USB>}
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
case $usb in
    /Volumes/WORK | /Volumes/MKWBUILD | /Volumes/Macintosh* | /) echo "no: $usb is not the console's USB drive" >&2; exit 2 ;;
    /Volumes/?*) ;;
    *) echo "no: $usb is not a volume mounted under /Volumes" >&2; exit 2 ;;
esac
mount | grep -q " on $usb " || { echo "no: $usb is not mounted" >&2; exit 2; }

nup="$here/Mario Kart World + Update 1.8/Mario Kart World + Update 1.8.0.nup"
exefs=/Volumes/MKWBUILD/game180/exefs
spirv=/Volumes/MKWBUILD/port-build/spirv
title=/Volumes/MKWBUILD/port-build/ps5/title/PPSA99180
for f in "$nup" "$exefs/main.npdm" "$spirv" "$title/eboot.bin"; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 2; }
done
need=$(( ( $(stat -f %z "$nup") >> 30 ) + 2 ))
free=$(df -g "$usb" | awk 'NR == 2 { print $4 }')
(( free >= need )) || { echo "does not fit: ~$need GB needed and $free GB left on $usb" >&2; exit 2; }

data=$usb/mkwps5
mkdir -p "$data/profile" "$data/logs" "$usb/mkwps5-title"
rsync -a "$exefs/" "$data/exefs/"
rsync -a --exclude '*.glsl' "$spirv/" "$data/spirv/"   # the GLSL is for reference, the game does not read it
rsync -a "$nup" "$data/"
rsync -a --delete "$title/" "$usb/mkwps5-title/PPSA99180/"
if [[ ! -f $data/portworld.ini ]]; then
    cat > "$data/portworld.ini" <<'EOF'
; Port World on PS5: first test (docs/PHASE5_TEST.md). Paths relative to this folder.
romfs = Mario Kart World + Update 1.8.0.nup
; the game's memory copied to the GPU, not imported: importing over the console's memory is untested
memory = mirror
; 1920x1080 at 59.94 Hz (2560x1440 or 3840x2160 if the TV offers them)
ps5_display = 1920x1080
EOF
fi
echo "USB ready: $data ($(du -sh "$data" | cut -f1)) and $usb/mkwps5-title/PPSA99180"
