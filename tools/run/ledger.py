#!/usr/bin/env python3
"""Memory breakdown and verdict of one run on the PS5 (memory roadmap, phase 0j).

Reads the UDP log of a run (work/scratch/runs/<name>/udp.log) and prints, per minute, what each memory item takes, its
slope (MiB/min) from minute --since, the projection of free memory to --project-to minutes, and a verdict.

  tools/run/ledger.py udp.log [--since 3] [--project-to 180] [--race-start 90] [--free-min 1500] [--json]

Exits with 0 on PASS and 1 on FAIL. Figures are MiB; hitches come with their fps.
"""
import argparse
import json
import re
import sys

# The patterns below match runtime log output (port/runtime); some tokens are still Spanish on the C side
# ("F4 recreated after removal", "F2 zero stand-in", "free direct memory"): rename both sides together.
RE_ALIVE = re.compile(r"alive ([0-9.]+) s, frames (\d+), flexible free (\d+) MiB.*?hitches >33/50/100 ms (\d+)/(\d+)/(\d+).*?largest free block (\d+) MiB")
RE_RECLAIM = re.compile(
    r"reclaim: parked (\d+) MiB, zero (\d+) MiB, packed (\d+) MiB, live (\d+) MiB \(incomp (\d+) MiB\), pin (\d+) MiB "
    r"\(zpool flex (\d+) \+ dir (\d+) MiB, used (\d+) MiB\); heap (\d+)/(\d+) MiB.*?ub (\d+) MiB \(ufree (\d+) MiB\).*?"
    r"free (\d+) MiB \(largest (\d+) MiB\)")
RE_LEDGER = re.compile(r"mem: ledger frame (\d+): (.*) \(MiB\)")
RE_TRIM = re.compile(r"trim #(\d+)")
RE_INCOMP = re.compile(r"incomp parked (\d+) MiB, woken <1m (\d+) <5m (\d+) <15m (\d+) later (\d+)")
RE_INCTEX = re.compile(r"of textures parked (\d+) MiB, woken <1m (\d+) <5m (\d+) <15m (\d+) later (\d+)")
RE_FLK = re.compile(r"flk: frames (\d+)-(\d+): F1 (\d+), F2 (\d+), F6 (\d+), F4 (\d+), F5 (\d+)")
RE_FT = re.compile(r"frametime: 60 s: (\d+) frames in ([0-9.]+) s, mean ([0-9.]+) fps, 1% low ([0-9.]+) fps, over 25 ms (\d+), 50 ms (\d+), 100 ms (\d+)")
RE_F4TRIM = re.compile(r"F4 recreated after removal.*after a trim")
RE_BAD = re.compile(r"FATAL|game error|image creation failed|left out: no image|F2 zero stand-in|out of memory")
RE_BALLAST = re.compile(r"ps5: ballast (\d+) of")
RE_BOOT = re.compile(r"free direct memory (\d+) MiB")
RE_RACE = re.compile(r"race: in a race at the start of (\S+)")
RE_CHANGEMAP = re.compile(r"seq: enter ChangeMap frame \d+ at ([0-9.]+) s")

GUEST = ["parked", "zero", "packed", "live", "incomp", "pin", "zpool_flex", "zpool_dir", "zpool_used", "cheap_use",
         "cheap", "guest_ub", "ufree", "free", "largest"]


def parse(path):
    t = 0.0
    rows = []          # (t, dict) one per reclaim or ledger line
    alive = []         # (t, frames, flex, h33, h50, h100, largest)
    ev = {"trim": [], "flk": [], "ft": [], "f4trim": [], "bad": []}
    info = {"ballast": 0, "boot_free": None, "races": []}
    last_map = None   # the last track load: a "race" with no load before it is the podium at the end of the cup
    with open(path, "rb") as f:
        for raw in f:
            line = raw.decode("utf-8", "replace")
            m = RE_ALIVE.search(line)
            if m:
                t = float(m.group(1))
                alive.append((t, int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)),
                              int(m.group(7))))
                continue
            m = RE_RECLAIM.search(line)
            if m:
                d = dict(zip(GUEST, map(int, m.groups())))
                m2 = RE_INCOMP.search(line)
                if m2:
                    d["incomp_parked"] = int(m2.group(1))
                    for k, v in zip(("woken_1m", "woken_5m", "woken_15m", "woken_later"), m2.groups()[1:]):
                        d[k] = int(v)
                m3 = RE_INCTEX.search(line)
                if m3:
                    d["tex_parked"] = int(m3.group(1))
                    for k, v in zip(("tex_woken_1m", "tex_woken_5m", "tex_woken_15m", "tex_woken_later"), m3.groups()[1:]):
                        d[k] = int(v)
                rows.append((t, d))
                continue
            m = RE_LEDGER.search(line)
            if m:
                d, tok, i = {}, m.group(2).split(), 0
                while i < len(tok):   # "name value" or "name count value"
                    name, vals = tok[i], []
                    i += 1
                    while i < len(tok) and re.fullmatch(r"-?[0-9.]+", tok[i]):
                        vals.append(float(tok[i]))
                        i += 1
                    if len(vals) == 1:
                        d[name] = vals[0]
                    elif len(vals) == 2:
                        d[name + "_n"], d[name] = vals[0], vals[1]
                if "gpu_driver" in d and "phys_chunks" in d:   # the driver's own share, without what the port asks for outside VMA
                    d["driver_own"] = d["gpu_driver"] - d["phys_chunks"] - d.get("placed", 0) - d.get("shadow", 0)
                rows.append((t, d))
                continue
            m = RE_TRIM.search(line)
            if m:
                ev["trim"].append((t, int(m.group(1))))
            m = RE_FLK.search(line)
            if m:
                ev["flk"].append((t,) + tuple(map(int, m.groups())))
            m = RE_FT.search(line)
            if m:
                ev["ft"].append((t, float(m.group(3)), float(m.group(4)), int(m.group(6)), int(m.group(7))))
            if RE_F4TRIM.search(line):
                ev["f4trim"].append(t)
            if RE_BAD.search(line):
                ev["bad"].append((t, line.strip()[:160]))
            m = RE_CHANGEMAP.search(line)
            if m:
                last_map = float(m.group(1))
            m = RE_RACE.search(line)
            if m:
                # only a real race: one that follows the load of its track (ChangeMap within the previous 60 s);
                # the podium ceremony at the end of each cup also prints "race: in a race" and loads no track
                # (check of the V4 script, 24/11: 5 "races" per cup)
                if last_map is not None and t - last_map <= 60.0:
                    info["races"].append((t, m.group(1)))
                last_map = None
            m = RE_BALLAST.search(line)
            if m:
                info["ballast"] = int(m.group(1))
            m = RE_BOOT.search(line)
            if m and info["boot_free"] is None:
                info["boot_free"] = int(m.group(1))
    return rows, alive, ev, info


def series(rows):
    cols = {}
    for t, d in rows:
        for k, v in d.items():
            cols.setdefault(k, []).append((t, float(v)))
    return cols


def slope(points, t0):
    """MiB/min by least squares from t0 (s); None with fewer than 4 points or less than 2 min."""
    p = [(t / 60.0, v) for t, v in points if t >= t0]
    if len(p) < 4 or p[-1][0] - p[0][0] < 2.0:
        return None
    n = len(p)
    mx, my = sum(x for x, _ in p) / n, sum(y for _, y in p) / n
    den = sum((x - mx) ** 2 for x, _ in p)
    return sum((x - mx) * (y - my) for x, y in p) / den if den else None


def at(points, t):
    best = None
    for pt, v in points:
        if pt <= t:
            best = v
    return best


def v4_script(a, out, failures):
    # (25/11: "must not be forgotten") the soak_gp_8x2 script enters the cup menu 4 times: cup A, cup B,
    # and in round 2 A and B again. The 4th entry (2nd cup of round 2, ~minute 51) has never been seen on
    # the console: it is checked here every time. The tracks loaded after each entry ("presence: cup menu
    # entry N" and "presence: course X" lines, since p229) must be, after the 4th, the same as after the 2nd.
    # (The "classic grand prix: ..." table is no use: it is printed whole at boot.)
    entries, current = [], None
    for l in open(a.log, errors="replace"):
        m = re.search(r"presence: cup menu entry (\d+)", l)
        if m:
            current = []
            entries.append(current)
            continue
        m = re.search(r"presence: course (\S+)", l)
        if m and current is not None and (not current or current[-1] != m.group(1)):
            current.append(m.group(1))
    out["script_entries"] = entries
    if not entries:
        status = "no \"presence: cup menu entry\" lines (executable older than p229): cannot be checked"
    elif len(entries) >= 4 and entries[3]:
        ok4 = entries[3][:len(entries[1])] == entries[1] or entries[3] == entries[1][:len(entries[3])]
        status = (f"SEEN and {'correct' if ok4 else 'WRONG'} (2nd: {', '.join(entries[1])}; "
                  f"4th: {', '.join(entries[3])})")
        if not ok4:
            failures.append("V4 script: the 4th entry does not repeat the tracks of the 2nd")
    else:
        status = f"NOT SEEN yet: the run reached {len(entries)} of 4 cup menu entries"
    out["script_4th_entry"] = status
    if not a.json:
        print(f"\nV4 script, 4th entry (2nd cup of round 2): {status}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("log")
    ap.add_argument("--since", type=float, default=3.0, help="minute from which the slope is measured")
    ap.add_argument("--project-to", type=float, default=180.0, help="minutes to which free memory is projected")
    ap.add_argument("--race-start", type=float, default=90.0, help="seconds of loading that do not count for the verdict")
    ap.add_argument("--free-min", type=float, default=1500.0, help="free MiB required (ballast already subtracted)")
    ap.add_argument("--slope-max", type=float, default=0.5, help="MiB/min allowed per column")
    ap.add_argument("--into-race", type=float, default=60.0, help="seconds after each race start at which races are compared")
    ap.add_argument("--round-max", type=float, default=50.0, help="MiB an item may grow from round 1 to round 2")
    ap.add_argument("--rounds", type=int, default=0, help="races per round (V4: 8); 0 = do not compare rounds")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--cutoff", default="", help="reason for the STRICT cutoff (summary.txt), listed first in the verdict")
    ap.add_argument("--errors-only", action="store_true",
                    help="V2 (injected failures): only FATAL, game error and F1/F2, and every announced failure must fire")
    ap.add_argument("--degradation", action="store_true",
                    help="V2-V5 with ballast (fable.md P4 27/11): only FATAL, game error, F1/F2 and abnormal end; and, if the "
                         "ballast is released (ps5: ballast released), free >= 1500 within <= 60 s and no F4/F5 from then + 60 s")
    a = ap.parse_args()

    rows, alive, ev, info = parse(a.log)
    if not alive:
        print("FAIL: the log has no heartbeats ([ps5] alive ...)")
        return 1
    cols = series(rows)
    dur = alive[-1][0]
    show = ["gpu_usage", "gpu_vma", "gpu_driver", "driver_own", "phys_chunks", "astc_bc7", "astc_rgba8", "targets",
            "targets_old", "targets_dead", "targets_over",
            "dup", "guest_ub", "live", "incomp", "incomp_parked", "woken_1m", "woken_5m", "woken_15m", "packed", "cheap",
            "free", "largest"]
    show = [c for c in show if c in cols]

    out = {"duration_s": dur, "ballast": info["ballast"], "boot_free": info["boot_free"], "table": [], "slopes": {}}
    if not a.json:
        print(f"run of {dur / 60:.1f} min, {alive[-1][1]} frames; ballast {info['ballast']} MiB; "
              f"direct free at boot {info['boot_free']} MiB")
        print("min  " + " ".join(f"{c[:11]:>11}" for c in show))
    m = 1
    while m * 60 <= dur + 30:
        vals = [at(cols[c], m * 60) for c in show]
        out["table"].append({"min": m, **{c: v for c, v in zip(show, vals)}})
        if not a.json:
            print(f"{m:3d}  " + " ".join(f"{v:11.0f}" if v is not None else f"{'-':>11}" for v in vals))
        m += 1 if dur < 1200 else 5

    t0 = a.since * 60
    failures = []
    if not a.json:
        print(f"\nslope since minute {a.since:g} (MiB/min):")
    for c in show:
        s = slope(cols[c], t0)
        out["slopes"][c] = s
        if s is None:
            continue
        if not a.json:
            print(f"  {c:14} {s:+8.2f}")
        # The roadmap (section 5) requires <= --slope-max for EVERY item of the breakdown (24/11: no change may
        # weaken the analysis). Excluded is only what is not a memory item: free and the gap (judged by minimum
        # and projection; going down is the bad direction) and the probes' cumulative counters (wake-ups).
        if c not in ("free", "largest", "incomp_parked") and not c.startswith(("woken_", "tex_woken_")) and s > a.slope_max:
            failures.append(f"{c} grows {s:+.2f} MiB/min")

    # free memory: minimum in race and projection
    free_pts = [(t, v) for t, v in cols.get("free", []) if t >= a.race_start]
    if free_pts:
        fmin = min(v for _, v in free_pts)
        out["free_min"] = fmin
        if fmin < a.free_min:
            failures.append(f"minimum free in race {fmin:.0f} MiB (< {a.free_min:.0f})")
        s = slope(cols["free"], t0)
        if s is not None:
            proj = free_pts[-1][1] + s * (a.project_to - dur / 60.0)
            out["free_projected"] = proj
            if not a.json:
                print(f"\nfree now {free_pts[-1][1]:.0f} MiB, slope {s:+.2f} MiB/min -> at {a.project_to:g} min: {proj:.0f} MiB")
            if proj < a.free_min:
                failures.append(f"free projected to {a.project_to:g} min: {proj:.0f} MiB (< {a.free_min:.0f})")
    elif alive and alive[-1][0] - a.race_start >= 20:   # a shorter race window need not carry any
        failures.append("no 'reclaim:' line in race (ps5_reclaim = 0?)")

    # trims, sentinels, hitches and smoothness in race
    trims = [n for t, n in ev["trim"] if t >= a.race_start]
    if trims:
        base = max([n for t, n in ev["trim"] if t < a.race_start] or [trims[0] - 1])
        if trims[-1] > base:
            failures.append(f"{trims[-1] - base} memory trims in race")
    f4 = sum(1 for t in ev["f4trim"] if t >= a.race_start)
    if f4:
        failures.append(f"F4 after a trim in race (at least {f4} lines)")
    f1 = sum(x[3] for x in ev["flk"] if x[0] >= a.race_start)
    f2 = sum(x[4] for x in ev["flk"] if x[0] >= a.race_start)
    f5 = sum(x[7] for x in ev["flk"] if x[0] >= a.race_start + 60)
    if f1 or f2:
        failures.append(f"F1 {f1}, F2 {f2}")
    if f5:
        failures.append(f"F5 {f5} re-uploads in race")
    h0 = next((x for x in alive if x[0] >= a.race_start), alive[-1])
    h = (alive[-1][3] - h0[3], alive[-1][4] - h0[4], alive[-1][5] - h0[5])
    out["hitches"] = h
    if h[0]:
        failures.append(f"hitches in race >33/50/100 ms (<30/20/10 fps): {h[0]}/{h[1]}/{h[2]}")
    ft = [x for x in ev["ft"] if x[0] >= a.race_start + 60]
    if ft:
        worst_mean, worst_low = min(x[1] for x in ft), min(x[2] for x in ft)
        out["fps_mean_min"], out["fps_1pc_min"] = worst_mean, worst_low
        if worst_mean < 59.5 or worst_low < 55.0:
            failures.append(f"smoothness: worst minute {worst_mean:.1f} fps mean, 1% low {worst_low:.1f} fps")
    bad = [x for x in ev["bad"] if x[0] >= 0]
    if a.errors_only:
        # V2 (roadmap, section 5 bis): passes with 0 FATAL and 0 F1/F2 and with every injected failure fired; the
        # relief lines ("out of memory ... textures trimmed", "image creation failed") are the relief working, not errors
        failures = []
        hard = [x for x in bad if re.search(r"FATAL|game error", x[1])]
        if hard:
            failures.append(f"{len(hard)} serious errors; the first at {hard[0][0]:.0f} s: {hard[0][1]}")
        f1a = sum(x[3] for x in ev["flk"]); f2a = sum(x[4] for x in ev["flk"])
        if f1a or f2a:
            failures.append(f"F1 {f1a}, F2 {f2a}")
        txt = open(a.log, errors="replace").read()
        armed, fired = len(re.findall(r"fail_alloc: call \d+ of \w+ will fail on purpose", txt)), \
            len(re.findall(r"fail_alloc: \w+ call \d+ failed on purpose", txt))
        out["injected_failures"] = [armed, fired]
        if armed == 0 or fired < armed:
            failures.append(f"injected failures: {fired} fired of {armed} announced")
    elif a.degradation:
        # (fable.md P4) controlled degradation: trims, F4/F5, hitches and slopes are expected with ballast
        failures = [f for f in failures if f.startswith(("F1 ", "cutoff abnormal end"))]
        hard = [x for x in bad if re.search(r"FATAL|game error|device lost|DEVICE_LOST", x[1])]
        if hard:
            failures.append(f"{len(hard)} serious errors; the first at {hard[0][0]:.0f} s: {hard[0][1]}")
        txt = open(a.log, errors="replace").read()
        m = re.search(r"ps5: ballast released at (\d+) s", txt)
        if m:
            tr = float(m.group(1))
            out["ballast_released"] = tr
            back = [(t, v) for t, v in cols.get("free", []) if tr <= t <= tr + 60 and v >= 1500]
            if not back:
                failures.append(f"free does not get back to >= 1500 MiB within 60 s of releasing the ballast (at {tr:.0f} s)")
            late4 = sum(1 for t in ev["f4trim"] if t >= tr + 60)
            late5 = sum(x[7] for x in ev["flk"] if x[0] >= tr + 60)
            if late4 or late5:
                failures.append(f"F4 {late4} / F5 {late5} after releasing the ballast + 60 s")
    elif bad:
        failures.append(f"{len(bad)} errors; the first at {bad[0][0]:.0f} s: {bad[0][1]}")
    if a.cutoff:
        failures.insert(0, f"cutoff {a.cutoff}")

    # (phase 0i) per race: what each column takes --into-race s after each race starts; from the second to the
    # last it must not grow more than --round-max MiB (what grows on each scene change piles up over hours)
    races = info["races"]
    out["races"] = []
    if len(races) >= 2:
        if not a.json:
            print(f"\nper race ({len(races)} started; values {a.into_race:g} s after each start):")
            print("  n    start  " + " ".join(f"{c[:10]:>10}" for c in show))
        for i, (rt, node) in enumerate(races):
            vals = [at(cols[c], rt + a.into_race) for c in show]
            out["races"].append({"n": i + 1, "t": rt, "node": node, **{c: v for c, v in zip(show, vals)}})
            if not a.json:
                print(f"  {i + 1:<3} {rt:7.0f}s " + " ".join(f"{v:10.0f}" if v is not None else f"{'-':>10}" for v in vals))
        # roadmap V4: --rounds N races per round; each race of round 2 against the same one of round 1
        if a.rounds:
            full = [r for r in out["races"] if r["t"] + a.into_race <= dur]
            pairs = [(full[i], full[i + a.rounds]) for i in range(a.rounds) if i + a.rounds < len(full)]
            if len(pairs) < a.rounds:
                failures.append(f"V4 incomplete: {len(full)} races measured of {2 * a.rounds} (round 2 not finished)")
            for r1, r2 in pairs:
                for c in show:
                    if c in ("free", "largest") or c.startswith(("woken_", "tex_woken_")) or c == "incomp_parked":
                        continue
                    if r1.get(c) is not None and r2.get(c) is not None and r2[c] - r1[c] > a.round_max:
                        failures.append(f"{c}: race {r2['n']} (round 2) {r2[c] - r1[c]:+.0f} MiB against race {r1['n']} (round 1)")
                if r1.get("free") is not None and r2.get("free") is not None and r1["free"] - r2["free"] > a.round_max:
                    failures.append(f"free: race {r2['n']} has {r1['free'] - r2['free']:.0f} MiB less free than race {r1['n']}")
    if a.rounds:
        v4_script(a, out, failures)
    out["verdict"] = "PASS" if not failures else "FAIL"
    out["reasons"] = failures
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print("\n" + ("PASS" if not failures else "FAIL:\n  - " + "\n  - ".join(failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
