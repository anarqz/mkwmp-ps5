#!/usr/bin/env python3
"""Closing criteria signed off by the maintainer on 27/11/2026 (fable.md, P2 and P5; the memory roadmap).

  tools/run/criteria.py udp1.log [udp2.log ...] [--since 10] [--until 60] [--max 0.2]

P2 (phase 4): for each log, the Theil-Sen slope (median of the pairwise slopes, robust to dlmalloc's steps) of
`cheap` (mapped heap) and `cheap_use` (in use) between minutes --since and --until; PASSES if the MEDIAN across the logs
is <= --max for both. The roadmap asks for 3 GPs of 60 min with the same binary.

P5 (phase 2): in each log, 0 contiguous failures and a minimum in-race gap >= max(2 x our largest contiguous request, 64 MiB).
The largest request is the maximum of "blocks max" and "heap/shm max" from the `mem: gaps` lines; the gap is the
`largest` of the reclaimer lines from --race-start seconds on.

P3 (phase 3; the maintainer's criterion of 28/11): free >= 1,500 in race (resident memory is logged but does not decide),
swap store re-reads < 5/min in race and 0 bad reads (`ps5: swap store` lines). With --p3.

Exits with 0 if everything PASSES and 1 if anything FAILS.
"""
import argparse
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ledger  # noqa: E402

RE_SWAP = re.compile(r"ps5: swap store: (\d+) MiB out now \((\d+) units written, (\d+) read back, worst ([0-9.]+) ms, (\d+) bad\)")
RE_CONTIG = re.compile(r"ours contiguous: blocks max (\d+) MiB \((\d+) failed\), heap/shm max (\d+) MiB \((\d+) failed\)")


def theil_sen(points):
    """MiB/min: median of (v_j - v_i) / (t_j - t_i) over all pairs; None with fewer than 4 points."""
    p = [(t / 60.0, v) for t, v in points]
    if len(p) < 4:
        return None
    sl = [(p[j][1] - p[i][1]) / (p[j][0] - p[i][0]) for i in range(len(p)) for j in range(i + 1, len(p))
          if p[j][0] > p[i][0]]
    return statistics.median(sl) if sl else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--since", type=float, default=10.0, help="first minute of the slope (P2)")
    ap.add_argument("--until", type=float, default=60.0, help="last minute of the slope (P2)")
    ap.add_argument("--max", type=float, default=0.2, help="MiB/min allowed for the median (P2)")
    ap.add_argument("--race-start", type=float, default=90.0, help="seconds of loading that do not count for the gap (P5)")
    ap.add_argument("--p3", action="store_true", help="also check the phase 3 criterion (resident, swap)")
    a = ap.parse_args()

    failures, p2 = [], {"cheap": [], "cheap_use": []}
    for log in a.logs:
        rows, alive, _ev, _info = ledger.parse(log)
        cols = ledger.series(rows)
        name = os.path.basename(os.path.dirname(os.path.abspath(log))) or log
        line = [f"{name}:"]
        for c in p2:
            pts = [(t, v) for t, v in cols.get(c, []) if a.since * 60 <= t <= a.until * 60]
            s = theil_sen(pts)
            if s is None:
                line.append(f"{c} no data")
                continue
            p2[c].append(s)
            line.append(f"{c} {s:+.2f} MiB/min")
        # P5: largest contiguous request and failures (maximum over all lines), minimum gap in race
        req = failed = 0
        with open(log, errors="replace") as f:
            for ln in f:
                m = RE_CONTIG.search(ln)
                if m:
                    req = max(req, int(m.group(1)), int(m.group(3)))
                    failed = max(failed, int(m.group(2)) + int(m.group(4)))
        lg = [v for t, v in cols.get("largest", []) if t >= a.race_start]
        need = max(2 * req, 64)
        if lg:
            gap_min = min(lg)
            line.append(f"min gap {gap_min:.0f} MiB, requires {need} (request {req}), contiguous failures {failed}")
            if gap_min < need:
                failures.append(f"P5 {name}: minimum gap {gap_min:.0f} MiB < {need} MiB (2 x {req}, at least 64)")
        else:
            line.append("gap no data")
        if failed:
            failures.append(f"P5 {name}: {failed} failed contiguous requests")
        if a.p3:
            live, parked = dict(cols.get("live", [])), dict(cols.get("parked", []))
            res = [(t, live[t] + parked.get(t, 0)) for t in sorted(live) if t >= a.race_start]
            if res:
                rmax = max(v for _, v in res)
                rs = theil_sen([(t, v) for t, v in res if t >= a.since * 60])
                line.append(f"resident max {rmax:.0f} MiB, slope {rs if rs is not None else 0:+.2f}")
                # (28/11) resident memory no longer decides the close: the game fills its texture pool (p285);
                # it is logged to keep track of it

            fr = [v for t, v in cols.get("free", []) if t >= a.race_start]
            if fr and min(fr) < 1500:
                failures.append(f"P3 {name}: minimum free {min(fr):.0f} MiB < 1,500")
            sw = []
            with open(log, errors="replace") as f:
                for ln in f:
                    m = RE_SWAP.search(ln)
                    if m:
                        sw.append(tuple(float(x) for x in m.groups()))
            if not sw:
                failures.append(f"P3 {name}: no swap store lines (ps5_swap = 0?)")
            else:
                dur = max((t for t, _ in cols.get("free", [(0, 0)])), default=0) / 60.0
                per_min = sw[-1][2] / dur if dur > 0 else 0
                line.append(f"swap {sw[-1][0]:.0f} MiB out, {per_min:.1f} re-reads/min, worst {sw[-1][3]:.2f} ms, "
                            f"{sw[-1][4]:.0f} bad")
                if per_min >= 5:
                    failures.append(f"P3 {name}: {per_min:.1f} swap re-reads per minute (>= 5)")
                if sw[-1][4]:
                    failures.append(f"P3 {name}: {sw[-1][4]:.0f} bad swap reads")
        print("  ".join(line))
    for c, v in p2.items():
        if not v:
            failures.append(f"P2: {c} no data")
            continue
        med = statistics.median(v)
        print(f"P2 {c}: median {med:+.2f} MiB/min over {len(v)} runs (requires <= {a.max:.2f}"
              f"{'; the roadmap asks for 3' if len(v) < 3 else ''})")
        if med > a.max:
            failures.append(f"P2: {c} median {med:+.2f} MiB/min > {a.max:.2f}")
    if len(a.logs) < 3:
        failures.append(f"P2: {len(a.logs)} runs; the roadmap asks for 3 GPs of 60 min with the same binary")
    print("\n" + ("PASS" if not failures else "FAIL:\n  - " + "\n  - ".join(failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
