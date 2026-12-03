"""Phase 0 memory balance (memory roadmap).

With the `mem: balance` lines (p226 onwards; ps5_mem.c ps5_balance_log), every item was sampled at the same instant by a
single thread: direct = free + game (ub) + RADV + C heap + direct zpool + spare + ballast + committed shared memory
+ rest;
flexible = free + used, and the used part is split by the sceKernelVirtualQuery walk (bytes committed as flexible and
as stack, by name). Closing criterion: the sum of the owned items plus free gives 12,016 + 720 MiB within ±150.

Without `mem: balance` lines (logs before p226) it does the old calculation with out-of-step samples, indicative only.

Usage: python3 tools/run/balance.py <udp.log> [--names]
"""
import re
import sys

L = open(sys.argv[1], errors="replace").read().splitlines()
show_names = "--names" in sys.argv

NUM = r"(\d+)"
# "mem: balance" is the token the runtime prints (port/runtime/platform/ps5_mem.c); keep it in step with the C side
rx = re.compile(
    r"mem: balance (\S+) t=(\d+): direct total (\d+) free (\d+) \(largest (\d+)\) = game_ub (\d+) \+ radv (\d+) "
    r"\(failed \d+\) \+ heap_c (\d+) \(in use (\d+), peak (\d+), segs \d+, arenas \d+, libc fallbacks (\d+)\) \+ "
    r"zpool_dir (\d+) \+ spare (\d+) \+ ballast (\d+); shm committed (\d+) objects (\d+) views (\d+) ranges (\d+); "
    r"flexible configured (\d+) free (\d+), zpool_flex (\d+); mapped committed: flexible (\d+) direct (\d+) "
    r"stack (\d+) other (\d+) \(reserved (\d+), (\d+) mappings\); took ([\d.]+) \+ ([\d.]+) ms")
rows = []
names = {}
for l in L:
    m = rx.search(l)
    if m:
        g = m.groups()
        v = dict(zip(["tag", "t", "dtot", "dfree", "dlarge", "ub", "radv", "heap", "heap_use", "heap_peak", "fallbacks",
                      "zdir", "spare", "ballast", "shm", "shm_obj", "shm_views", "shm_ranges", "fconf", "ffree", "zflex",
                      "m_flex", "m_dir", "m_stack", "m_other", "reserved", "maps", "took1", "took2"], g))
        for k in v:
            if k != "tag": v[k] = float(v[k])
        rows.append(v)
        continue
    m = re.search(r"mem: balance (\S+) names (\w+):(.*)", l)
    if m:
        names[(m.group(1), m.group(2), len(rows))] = m.group(3).strip()

if not rows:
    # old calculation, indicative only (out-of-step samples)
    radv = None; flex = None; out = []; t = 0
    for l in L:
        m = re.search(r"mem: ledger radv frame (\d+): (.*)", l)
        if m:
            radv = sum(int(x) for x in re.findall(r"\w+ \d+ (\d+) \(peak", m.group(2)))
        m = re.search(r"alive ([\d.]+) s.*flexible free (\d+) MiB", l)
        if m: t = float(m.group(1)); flex = int(m.group(2))
        m = re.search(r"reclaim: .*pin (\d+) MiB \(zpool flex (\d+) \+ dir (\d+).*heap (\d+)/(\d+) MiB.*ub (\d+) MiB.*free (\d+) MiB \(largest", l)
        if m and radv is not None and flex is not None:
            pin, zf, zd, hu, hm, ub, fr = map(int, m.groups())
            held = 12016 - fr
            out.append((t, held, ub, radv, hm, zd, held - ub - radv - zd, 720 - flex, zf))
    print("(no 'mem: balance' lines: old calculation with out-of-step samples, indicative only)")
    print("  t(s)    direct_used   game(ub)  radv    heap  zpool_dir  direct_unexplained | flex_used zpool_flex")
    for i, r in enumerate(out):
        if i % max(1, len(out) // 14) == 0 or i == len(out) - 1:
            print("%6.0f %10d %10d %7d %6d %8d %12d          | %6d %6d" % r)
    sys.exit(0)

print("Balance with simultaneous samples (MiB). Direct: used = total - free; owned = ub + RADV + C heap + "
      "direct zpool + spare + ballast + committed shared memory.")
print("Flexible: used = configured - free; owned = committed as flexible + stack (sceKernelVirtualQuery).")
print("   point     t |    direct used      owned    unowned |    flexible used      owned    unowned | total unowned "
      "|   C_heap  shm_comm  took(ms)")
worst = 0
for v in rows:
    d_used = v["dtot"] - v["dfree"]
    # committed shared memory (libps5platform's ps5_vrange_commit) is direct: p226 showed all of the flexible memory
    # owned in the walk (executable 390 MiB + anonymous + libc.prx + stack) and the library only asks the kernel
    # for direct or anonymous (flexible) memory; with it, the mapped direct memory matches the owners to the MiB (10,715/10,714)
    d_own = v["ub"] + v["radv"] + v["heap"] + v["zdir"] + v["spare"] + v["ballast"] + v["shm"]
    f_used = v["fconf"] - v["ffree"]
    f_own = v["m_flex"] + v["m_stack"]
    rest = (d_used - d_own) + (f_used - f_own)
    worst = max(worst, abs(rest))
    print("%8s %5d | %12.0f %10.0f %10.0f | %13.0f %10.0f %10.0f | %10.0f      | %8.0f %8.0f  %5.0f+%-5.0f" % (
        v["tag"], v["t"], d_used, d_own, d_used - d_own, f_used, f_own, f_used - f_own, rest, v["heap"], v["shm"],
        v["took1"], v["took2"]))
v = rows[-1]
print("\nLast line: direct total %.0f, flexible configured %.0f; committed mappings: flexible %.0f, direct %.0f, "
      "stack %.0f, other %.0f, reserved %.0f (%.0f mappings); heap fallbacks to libc: %.0f" % (
          v["dtot"], v["fconf"], v["m_flex"], v["m_dir"], v["m_stack"], v["m_other"], v["reserved"], v["maps"],
          v["fallbacks"]))
if show_names:
    for (tag, cls, i), s in names.items():
        print("  %-7s %-8s %s" % (tag, cls, s))
print("\nVERDICT: %s (worst rest %.0f MiB; criterion ±150)" % ("BALANCES" if worst <= 150 else "DOES NOT BALANCE", worst))
sys.exit(0 if worst <= 150 else 1)
