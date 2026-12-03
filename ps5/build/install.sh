#!/bin/bash
# Uploads the staged title (build.sh) to the PS5 over FTP as a folder install, for development:
#   <dest>/{eboot.bin,sce_sys/,sce_module/}   the title, which ShadowMountPlus registers
#   <dest>/mkwmp/                             exefs/, spirv/, mods/, pipeline-pairs.bin, mkwmp.ini, and the .nup
# For players the package is simpler: ps5/package/make_ffpkg.sh, and ps5/package/README.md to install it.
#
#   bash ps5/build/install.sh <ps5-ip>[:port] [game .nup]     (port 2121 by default: ftpsrv)
#   MKWMP_DEST=<folder>      the title folder on the console (default /data/homebrew/PPSA99180)
#   MKWMP_FTP_ONLY=title     only eboot.bin, sce_sys/ and sce_module/: what a rebuild changes
#   MKWMP_LOG_TO=<pc-ip>     the title also sends each log line over UDP to <pc-ip>:18194 (ps5/toolchain/udp_log.py)
# Your mkwmp.ini on the console is never overwritten. Close the game on the PS5 first.
set -euo pipefail
host=${1:?usage: install.sh <ps5-ip>[:port] [game .nup]}
[[ $host == *:* ]] || host=$host:2121
NUP=${2:-${MKWMP_NUP:-}}
REPO=${REPO:-$(cd "$(dirname "$0")/../.." && pwd)}
src=$REPO/port/build/ps5-install/PPSA99180
dest=${MKWMP_DEST:-/data/homebrew/PPSA99180}
data=$dest/mkwmp
ftp=ftp://$host
for f in "$src/eboot.bin" "$src/sce_sys/param.json" "$src/mkwmp/exefs/main.npdm"; do
    [[ -e $f ]] || { echo "missing: $f (run ps5/build/build.sh first)" >&2; exit 2; }
done
curl -s --max-time 10 "$ftp/" >/dev/null || { echo "no FTP answer at $host" >&2; exit 2; }
lf() { lftp -e "set cmd:fail-exit yes; set net:max-retries 3; set net:timeout 20; set ftp:passive-mode yes; $1; quit" "$ftp"; }
mirror() { echo "copying $1 -> $2"; lf "mirror -R --ignore-time --no-perms --parallel=8 ${3:-} '$1' '$2'"; }
put() { echo "uploading $2"; lf "put '$1' -o '$2'"; }

lf "mkdir -p '$dest'" 2>/dev/null || true
mirror "$src" "$dest" "--exclude-glob mkwmp/*"
put "$src/sce_sys/param.json" "$dest/sce_sys/param.json"   # always: mirror compares sizes only
put "$src/eboot.bin" "$dest/eboot.bin"
[[ ${MKWMP_FTP_ONLY:-} == title ]] && { echo "title installed in $dest"; exit 0; }
mirror "$src/mkwmp/exefs" "$data/exefs"
mirror "$src/mkwmp/spirv" "$data/spirv"
mirror "$src/mkwmp/mods" "$data/mods"
put "$src/mkwmp/pipeline-pairs.bin" "$data/pipeline-pairs.bin"
lf "cls '$data/mkwmp.ini'" >/dev/null 2>&1 || put "$src/mkwmp/mkwmp.ini" "$data/mkwmp.ini"   # never over yours
if [[ -n ${MKWMP_LOG_TO:-} ]]; then
    tmp=$(mktemp); echo "$MKWMP_LOG_TO:18194" > "$tmp"; put "$tmp" "$data/log_udp"; rm -f "$tmp"
fi
lf "mkdir -p '$data/profile' '$data/logs'" 2>/dev/null || true
if [[ -n $NUP ]]; then
    echo "uploading the .nup (about 22 GB, resumable)"
    curl -sS -C - -T "$NUP" "$ftp$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$data/$(basename "$NUP")")"
fi
echo "installed: $dest (title) and $data (data)"
