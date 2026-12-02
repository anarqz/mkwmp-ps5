# What to take from mkw-recomp 0.1.13 → 0.1.21 (code, not UI)

Written 2026-12-02 from a read of upstream (adriadam10/mkw-recomp, `v0.1.13..v0.1.21`: 632 commits, 342 in
`runtime/`, `recomp/`, `sm86/`) against this tree. Nothing here is built or measured yet: every row is a plan.

**The base is not plain 0.1.13.** Several later upstream commits are already here (7a84e5a, 0a5a1001, 23ae4003,
e24822e6, d38118c3, da785cd, the audio rate match 271501c7 / fff0e7db / 01511e6c); the closest match is upstream
`main` of about 17 Nov, before 0.1.14. Each "absent" below was checked by grepping `port/runtime`.

**Not in this range:** any change to timed waits, clocks or ticks, and `frame_jit.c` (`PW_LOW_LATENCY`) is unchanged.
Upstream does not explain the online stalls (0.5–1.5 s): that cause is on the PS5 side (followed separately).
No `recomp/` translator change either: nothing below needs the game's C generated again.

## The plan, in order

Each step: one change, built, an A/B on the console where it can be switched (`PW_AB`), the log compared, then
committed. Measured on the console: 1% low ~29 fps, 33–100 ms hitches, ASTC decoded on the GPU at every launch.

### 0. No code: settings to try first

| What | How | Why |
|---|---|---|
| Queue order only when needed | `PW_QUEUE_WAITS=ab` with `PW_AB`, 1-player race | +1.84 ms/frame on a 4-core Deck in single-player races (a7673814 measured it) |
| The fast clock is on | the log's `ps5: clock` line; `ps5_tsc = 1` | the code default is 0: ~20 µs per `clock_gettime` without it (`ps5_sync.c`) |
| Split-screen hold | `queue_hold_ms = 50` | f8fb6b4c: 3 ms let held submissions go out of order |

### 1. Small and safe

| Commits | What | Benefit | Effort | Where |
|---|---|---|---|---|
| fa77a079 | a held submission no longer marks a later one replayed (copies freed before the replay read them: "corrupt command record") | stability, high | S | `gfx/vk/device/vk_backend.c:462` |
| 924e8f43 (hostfn part) | host-function calls counted per thread, no locked add (~1.3 M calls/s bouncing a line between the Zen 2 CCXs) | CPU, medium | S | `cpu/hostfn.c:227/232` |
| cb6120ed | `plat_mem_readable` refuses a range that wraps past 2^64 (a crash walk faulted inside the handler and hid the crash) | stability, low | S | `platform/ps5_mem.c:2224` |
| 1de321a5 → de5c3101 | GetThreadCoreMask returns the guest's ideal core: the game copies it to its network thread | online placement, unverified | S | `core/kernel/kernel_svc.c:190`, `kernel.c`, `kernel_int.h` |

### 2. Medium, measured one by one

| Commits | What | Benefit | Effort | Notes |
|---|---|---|---|---|
| 8d0df871 → 8ca3cf09 → 86a6e6e8 (+ `probes/fps_probe.c`) | `fps = auto` fixed: steps up only when game time is really lost, a grace on trials, a faster interval tried under 30 | 1% lows, high | M | the PS5 pins `fps = 60` because auto jumped 60/30/15; feed it the 60 Hz ticks `game.c` has (no LOGIC_HZ) |
| a2b01e00, fdca7413, 5754657b | uniform snapshot on the texture workers and in two batches, the first after 16 draws | GPU starts ~1.7 ms sooner per big submission | M | `PW_UBO_SNAPSHOT` + `memory = import` copy every range here |
| ea206233 → e5625908 → 6c9d3e38 | texture write-back and upload flush wait for the GPU without `tex_lock` / `cmd_lock` | chunk threads slept 228 ms/s on `tex_lock` | M | 6c9d3e38 meets the port's own edits in `vk_mem_upload.c` |
| 57151073 | recording copies without control memory are released (a leak) | memory | M | count them first (`n_noctl`): upstream saw it at 1440 lines, none at 1080 |

### 3. Large, worth it

| Commits | What | Benefit | Effort | Notes |
|---|---|---|---|---|
| bbd47714 → 8381e246 → f0529143 | ASTC write-back cache: textures decoded once, kept on disk (capped) | hitches, high: Deck (no ASTC either) 1% low 12 → 23–24, frames over 50 ms 8/14 → 0 | M–L | the PS5 log shows ASTC decoded on the GPU at every launch; disk capped by `TEXPRE_MAX_MIB` |
| ffacd27c | PGO for the generated code (-O2 with a profile) | −15 % of game-thread cycles | L | here the game C builds at `-O1` (`tools/build/build.py:61`); needs an instrumented title, `.profraw` out of the console, and prospero-clang's profile runtime (unverified) |
| c9fd1c87 | `PASS_HAZARDS`: no full barrier before an independent pass | GPU −1.6 ms on RDNA2 + RADV, the PS5's GPU family | M | off by default upstream: an A/B |
| 436de870 | queue order points at the recording copies instead of copying them | game threads 1.72 → 0.42 ms/frame (2 players) | L | rewrites `nvn_qorder.c` / `nvn_api_cmd.c`, much changed here |
| a7673814, e99ed6fe, b188cb6d, 674af978 | shadow draws at 3–4 players; per-thread draw census; `QUEUE_WAITS=auto` | −0.4 µs/draw, less queue-order cost | M | step 0's A/B decides whether to |
| 9fbe69fc → 90508ff6 | snapshot per submission, buffers up to 256 KiB | flickering shadows/quads with imported memory | M | the PS5's `memory = import` is upstream's UDMABUF case |

### Kept in mind, not planned

- Diagnostics that would help the online stall: `MKW_SIMTRACE` (d3c3e87a: every guest wake/block/timeout),
  graph checks (bd2a8deb, e8d9986d, d5ca7eb7).
- `MERGE_SIMD` / `WB_PAR` (3d67c711, f830c8a0, da3b5fef): only if the console log shows merge-back time.
- `COPY_CACHE` (22bd7c64): its gain was Windows heap faults; FreeBSD's allocator may already keep the blocks.

### Not for the PS5

Windows-, Linux- or NVIDIA-only (DLSS/FSR/Reflex, UDMABUF, 16 KiB pages, RTKit, FAST_CORES for hybrid CPUs, PGO's
Windows plumbing); what the PS5's settings or RADV already cover (sparse images off, depth clip, `replay_par_threads`);
`MEM_SPILL` and the VRAM reserve (the PS5 has its own reclaim); texture prefetch (VRAM peak 5.9 → 8.7 GB, too much for
12 GB); bindless and other experiments upstream measured no gain from; LOGIC_HZ (hidden upstream, unfinished); input
wheels; plugin API changes (MKWMP's side, already handled).
