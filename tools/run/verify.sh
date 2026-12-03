#!/bin/bash
# Quick verification ladder (memory roadmap, section 5 bis). Each step runs only if the previous one passes; the
# verdict of each one comes from tools/run/ledger.py and is recorded in work/reports/verify.tsv.
#
#   tools/run/verify.sh pNNN [V1 V2 V3 V4 V5 D ...]   (no list: V1 V3 V5; CONTINUE=1 carries on after a FAIL)
#
# Needs work/references/pNNN-mesa7523/{eboot.bin,portworld.ini.base}: the base ini is the one of that version's normal
# test (autopilot, no vibration, flk = 1); each step adds its own lines to it. It does not reinstall any reference when
# it finishes (23/11). Steps: V1 boot and 1 min of racing; V2 injected failures at the five points with relief
# (phase 0h); V3 a race with 1,024 MiB of ballast; V4 the whole cup (4 tracks, 4 scenes) with 512 MiB of ballast,
# compared race by race (phase 0i); V5 10 min with projection to 180. V0: the Mac tests (make test).
# Step D (phase 0d, separate): the cost of the flicker detector, like V1 with flight = 1.
set -uo pipefail
cd "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
ver=${1:?usage: verify.sh pNNN [steps]}; shift
steps=("$@"); [ ${#steps[@]} -eq 0 ] && steps=(V1 V3 V5)
R=work/references/$ver-mesa7523
D=/mnt/ext1/homebrew/PPSA99180/mkwps5; U=ftp://${PS5:-192.168.1.100}:2121
[ -f "$R/eboot.bin" ] && [ -f "$R/portworld.ini.base" ] || { echo "missing $R/eboot.bin or $R/portworld.ini.base" >&2; exit 2; }
pgrep -f udp_log.py >/dev/null || { echo "missing the receiver: python3 ps5/toolchain/udp_log.py work/scratch/ps5_udp.log &" >&2; exit 2; }
mkdir -p work/reports
tsv=work/reports/verify.tsv
[ -f "$tsv" ] || printf 'date\tversion\tstep\tverdict\tfree_min\tfree_180\thitches_33_50_100\tfps_mean_min\tfps_1pc_min\treasons\n' > "$tsv"
sha=$(shasum -a 256 "$R/eboot.bin" | cut -c1-16)
until nc -z -G 3 "${PS5:-192.168.1.100}" 2121 2>/dev/null; do sleep 10; done
curl -sS --max-time 180 -T "$R/eboot.bin" "$U/mnt/ext1/homebrew/PPSA99180/eboot.bin" || { echo "could not upload the eboot" >&2; exit 2; }
# the sequence nodes: without them the log does not mark the races (race: in a race at the start of ...) and V4 cannot be read
[ -f /Volumes/MKWBUILD/port-build/seq_nodes-180.tsv ] && curl -sS --max-time 30 -T /Volumes/MKWBUILD/port-build/seq_nodes-180.tsv "$U$D/seq_nodes-180.tsv"
echo "$ver ($sha) installed $(date +%T)"

run_step() {   # run_step <step> <seconds> <ledger args> -- <ini lines>
    local v=$1 secs=$2; shift 2
    local largs=()
    while [ $# -gt 0 ] && [ "$1" != -- ]; do largs+=("$1"); shift; done
    [ $# -gt 0 ] && shift
    local name=$ver-$v ini=work/scratch/portworld.ini.$ver-$v
    # the step's lines go before the first section ([display]) so they stay general keys
    # (24/11: macOS awk does not accept newlines in -v and left the ini empty; it is done with Python)
    python3 - "$R/portworld.ini.base" "$ini" "$@" <<'PY'
import sys
base, out, add = sys.argv[1], sys.argv[2], sys.argv[3:]
lines, done, res = open(base).read().splitlines(), False, []
for l in lines:
    if not done and l.startswith("["):
        res += add; done = True
    res.append(l)
if not done:
    res += add
open(out, "w").write("\n".join(res) + "\n")
PY
    # safety: an empty ini or one without the game is not uploaded (the test would be worthless)
    if ! grep -q '^romfs' "$ini" || [ "$(wc -l < "$ini")" -lt 20 ]; then echo "   ini $ini malformed: not uploaded" >&2; return 2; fi
    for l in "$@"; do case "$l" in \;*) ;; *) grep -qxF "$l" "$ini" || { echo "   '$l' missing from the ini" >&2; return 2; } ;; esac; done
    curl -s --max-time 20 -Q "DELE $D/portworld.ini" "$U/" -o /dev/null
    curl -sS --max-time 20 -T "$ini" "$U$D/portworld.ini" || return 2
    echo "== $v: $secs s; ini + [$*]"
    # every step stops at the first failure, as the roadmap requires (section 5): a test that fails is already a FAIL,
    # and the trend only matters when nothing fails (24/11, reverted the disabled cutoff in V4/V5)
    # (fable.md P4 27/11) STRICT only without ballast (V1, V5); with ballast (V3, V4) controlled degradation: no cutoff
    local strict=1; case " ${largs[*]} " in *" --degradation "*) strict=0 ;; esac
    STRICT=$strict ps5/agent/run_test.sh "$name" "$secs" 30 > "work/scratch/runs/$name.out" 2>&1
    local log=work/scratch/runs/$name/udp.log
    echo "   binary: $(grep -a -m1 'Port World' "$log" | sed 's/.*(Port World //; s/).*//') (eboot $sha)"
    # the STRICT cutoff reason (summary.txt) goes first in the verdict: at the edge of the race window ledger.py
    # could miss it (V5 of p226: F4 at 90 s and only a false reason)
    local cut; cut=$(grep -o 'STRICT: .*' "work/scratch/runs/$name/summary.txt" 2>/dev/null | head -1)
    [ -n "$cut" ] && largs+=(--cutoff "$cut")
    # (25/11, V5 of p237) a run that does not end on time (frozen, closed, console not responding) is a FAIL even if
    # the ledger has no reason: run_test.sh says so in the first line of summary.txt
    # ("test ..." and "timeout" are run_test.sh's own output: keep them in step with ps5/agent/run_test.sh)
    local ending; ending=$(head -1 "work/scratch/runs/$name/summary.txt" 2>/dev/null | sed -E 's/^test [^,]*, [0-9-]+ [0-9:]+: //')
    case "$ending" in "timeout"*|STRICT:*|"") ;; *) [ -z "$cut" ] && largs+=(--cutoff "abnormal end: $ending") ;; esac
    local j; j=$(python3 tools/run/ledger.py "$log" --json "${largs[@]}"); local rc=$?
    python3 - "$j" "$ver" "$v" >> "$tsv" <<'PY'
import json, sys, time
d = json.loads(sys.argv[1])
t = d.get("hitches", ["", "", ""])
print("\t".join(str(x) for x in [time.strftime("%F %T"), sys.argv[2], sys.argv[3], d["verdict"], d.get("free_min", ""),
      round(d["free_projected"]) if "free_projected" in d else "", "/".join(map(str, t)), d.get("fps_mean_min", ""),
      d.get("fps_1pc_min", ""), "; ".join(d["reasons"])]))
PY
    python3 tools/run/ledger.py "$log" "${largs[@]}" | sed -n '/^PASS/,$p;/^FAIL/,$p'
    grep -m1 '^end' "work/scratch/runs/$name.out"
    return $rc
}

for v in "${steps[@]}"; do
    case $v in
    V1) run_step V1 180 --race-start 90 --since 1.5 -- "; verify V1" ;;
    V2) run_step V2 150 --race-start 60 --since 1 --errors-only -- "fail_alloc = cmd_buf:200,qorder:3,tex_pin:300,staging:50,image:400" ;;
    D) run_step D 180 --race-start 90 --since 1.5 -- "flight = 1" "flight_flicker = 25" "flight_flicker_dumps = 10" ;;
    V3) run_step V3 360 --race-start 90 --since 2 --free-min 476 --degradation -- "ps5_ballast_mib = 1024" "ps5_ballast_free_s = 240" ;;   # 1,500 - 1,024 of ballast
    # V4 (the maintainer's decision, 24/11): Grand Prix, two cups x 2 rounds = 8 tracks x 2, about 64 min, 512 MiB of ballast;
    # round 2 equal to round 1 (±50 MiB) race by race
    V4) curl -sS --max-time 30 -T work/scratch/soak_gp_8x2.txt "$U$D/soak_gp_8x2.txt" || return 2
        run_step V4 3960 --race-start 90 --since 3 --free-min 988 --into-race 60 --round-max 50 --rounds 8 --degradation -- \
            "ps5_ballast_mib = 512" "ps5_ballast_free_s = 3700" "input_script = $D/soak_gp_8x2.txt" ;;   # free: 1,500 - 512 of ballast
    V5) run_step V5 600 --race-start 90 --since 3 --project-to 180 -- "; verify V5" ;;
    V0) echo "== V0: the Mac tests (make test: repo_guard + tests/test_*.py)"
        if make test > "work/scratch/runs/$ver-V0.out" 2>&1; then r=PASS; m=""; else r=FAIL; m="make test (work/scratch/runs/$ver-V0.out)"; fi
        printf '%s\t%s\tV0\t%s\t\t\t\t\t\t%s\n' "$(date '+%F %T')" "$ver" "$r" "$m" >> "$tsv"
        echo "$r"; [ "$r" = PASS ] ;;
    *) echo "unknown step: $v" >&2; exit 2 ;;
    esac || { [ "${CONTINUE:-0}" = 1 ] && { echo "$ver: FAIL at $v; CONTINUE=1, carrying on"; failed=1; continue; }
              echo "$ver: FAIL at $v; stopping (work/reports/verify.tsv)"; exit 1; }
done
[ "${failed:-0}" = 1 ] && { echo "$ver: FAIL (see work/reports/verify.tsv)"; exit 1; }
echo "$ver: PASS ${steps[*]}"
