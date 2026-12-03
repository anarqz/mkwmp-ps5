#!/usr/bin/env bash
# Phase 5: installs the title and its data on the PS5's SECOND drive over FTP, never on the main one (/data): the maintainer's
# rule (2026-11-18) and CLAUDE.md. ShadowMountPlus scans /mnt/ext1/homebrew/<TITLEID>/ and registers the title from there.
#
#   ps5/toolchain/ftp_install.sh [ps5_ip[:port]]           (default 192.168.1.100:2121)
#   PW_FTP_ONLY=title ps5/toolchain/ftp_install.sh         (only eboot.bin/sce_sys/sce_module: what changes with each build)
#
# Leaves on the console:
#   /mnt/ext1/homebrew/PPSA99180/{eboot.bin,sce_sys/,sce_module/}
#   /mnt/ext1/homebrew/PPSA99180/mkwps5/{exefs/,spirv/,profile/,logs/,portworld.ini,<.nup>}
# ShadowMountPlus turns eboot.bin (SELF) into an ELF when installing it: its size changes on the console and mirror uploads it again.
# The data goes inside the title's folder because a title launched by ShadowMountPlus sees it as /app0 even when it cannot see
# /mnt (RetroArch, on that console: "root=/app0"); ps5_boot looks in /mnt/usb*/mkwps5, /mnt/ext*/mkwps5 and /app0/mkwps5.
# Uploads only what is missing or changed size (the .nup is 22 GB), with lftp. Run it only with the maintainer's explicit permission.
set -euo pipefail
host=${1:-192.168.1.100:2121}
[[ $host == *:* ]] || host=$host:2121
dest=/mnt/ext1/homebrew/PPSA99180
case $dest in /mnt/ext1/*) ;; *) echo "no: $dest is not on the second drive" >&2; exit 2 ;; esac
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
nup="$here/Mario Kart World + Update 1.8/Mario Kart World + Update 1.8.0.nup"
exefs=/Volumes/MKWBUILD/game180/exefs
spirv=/Volumes/MKWBUILD/port-build/spirv
title=/Volumes/MKWBUILD/port-build/ps5/title/PPSA99180
for f in "$nup" "$exefs/main.npdm" "$spirv" "$title/eboot.bin" "$title/sce_sys/icon0.png"; do
    [[ -e $f ]] || { echo "missing: $f" >&2; exit 2; }
done
ftp=ftp://$host
curl -s --max-time 10 "$ftp/mnt/ext1/" >/dev/null || { echo "no FTP answer at $host, or /mnt/ext1 is missing" >&2; exit 2; }

command -v lftp >/dev/null || { echo "lftp missing (brew install lftp)" >&2; exit 2; }
# lftp: one session, 8 parallel transfers, compares by size (not by date); spirv/ is 46,000 small files
lf() { lftp -e "set cmd:fail-exit yes; set net:max-retries 3; set net:timeout 20; set ftp:passive-mode yes; $1; quit" "$ftp"; }
mirror() {   # mirror LOCAL_DIR REMOTE_DIR [lftp mirror options]
    local src=$1 dst=$2; shift 2
    echo "copying $src -> $dst"
    lf "mirror -R --ignore-time --no-perms --parallel=8 --exclude-glob ._* --exclude-glob .DS_Store $* '$src' '$dst'"
}
put() { echo "uploading $2"; lf "put '$1' -o '$2'"; }
# the .nup, with curl: lftp "put -c" fails with this server ("file size increased during transfer", 2026-11-18). -C - resumes
put_resume() { echo "uploading $2 (resumable)"; curl -sS -C - -T "$1" "$ftp$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$2")"; }
mirror "$title" "$dest"
# sce_sys always: mirror compares by size, and a new param.json can be the same size (MKW Recomp -> Port World, 909 bytes)
for f in param.json icon0.png; do put "$title/sce_sys/$f" "$dest/sce_sys/$f"; done
# eboot.bin always too: mirror compares only the size (--ignore-time), and two builds can be the same size
# (title rename, 10 letters both: 2026-11-19, the console kept the old executable)
put "$title/eboot.bin" "$dest/eboot.bin"
# the PS5_MihawkGen network weights (frame generation, gfx/vk/device/vk_mihawkgen.cpp), in the data folder:
# from work/refs/ps5-mihawkgen (GPL-3, c57232a), 1.7 MB; uploaded if their size changes
net="$here/work/refs/ps5-mihawkgen/framegen/models/network.fgw"
if [[ -f $net ]]; then
    lf "mkdir -p '$dest/mkwps5/framegen'" 2>/dev/null || true
    put "$net" "$dest/mkwps5/framegen/network.fgw"
fi
[[ ${PW_FTP_ONLY:-} == title ]] && { echo "title installed in $dest"; exit 0; }
data=$dest/mkwps5
mirror "$exefs" "$data/exefs"
mirror "$spirv" "$data/spirv" --exclude-glob '*.glsl'   # the GLSL is for reference, the game does not read it
ini="$here/ps5/portworld.ini.ps5"   # the tested configuration (run 39); an existing portworld.ini is not overwritten
lf "cls '$data/portworld.ini'" >/dev/null 2>&1 || put "$ini" "$data/portworld.ini"
# log_udp: which Mac the title sends a copy of each log line to (ps5_log.c; received by ps5/toolchain/udp_log.py)
mac=$(ipconfig getifaddr en0 || ipconfig getifaddr en1 || true)
if [[ -n $mac ]]; then
    udp=$(mktemp "$here/work/scratch/log_udp.XXXXXX"); echo "$mac:18194" > "$udp"
    lf "put '$udp' -o '$data/log_udp'"; rm -f "$udp"
fi
lf "mkdir -p '$data/profile' '$data/logs'" 2>/dev/null || true
put_resume "$nup" "$data/$(basename "$nup")"
echo "installed: $dest (title) and $data (data)"
