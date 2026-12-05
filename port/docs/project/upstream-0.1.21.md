# What to take from mkw-recomp 0.1.13 → 0.1.21 (code, not UI)

Written 2026-12-02 from a read of upstream (adriadam10/mkw-recomp, `v0.1.13..v0.1.21`: 632 commits, 342 in
`runtime/`, `recomp/`, `sm86/`) against this tree. Nothing here is built or measured yet: every row is a plan.

**The base is not plain 0.1.13.** Several later upstream commits are already here (7a84e5a, 0a5a1001, 23ae4003,
e24822e6, d38118c3, da785cd, the audio rate match 271501c7 / fff0e7db / 01511e6c); the closest match is upstream
`main` of about 17 Nov, before 0.1.14. Each "absent" below was checked by grepping `port/runtime`.

**Not in this range:** any change to timed waits, clocks or ticks, and `frame_jit.c` (`MKWMP_LOW_LATENCY`) is unchanged.
Upstream does not explain the online stalls (0.5–1.5 s): that cause is on the PS5 side (followed separately).
No `recomp/` translator change either: nothing below needs the game's C generated again.

## The plan, in order

Each step: one change, built, an A/B on the console where it can be switched (`MKWMP_AB`), the log compared, then
committed. Measured on the console: 1% low ~29 fps, 33–100 ms hitches, ASTC decoded on the GPU at every launch.

### 0. No code: settings to try first

| What | How | Why |
|---|---|---|
| Queue order only when needed | `MKWMP_QUEUE_WAITS=ab` with `MKWMP_AB`, 1-player race | +1.84 ms/frame on a 4-core Deck in single-player races (a7673814 measured it) |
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
| a2b01e00, fdca7413, 5754657b | uniform snapshot on the texture workers and in two batches, the first after 16 draws | GPU starts ~1.7 ms sooner per big submission | M | `MKWMP_UBO_SNAPSHOT` + `memory = import` copy every range here |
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

### Status (2026-12-02)

- Done: fa77a079, 924e8f43, cb6120ed, de5c3101; fps=auto (8d0df871, 8ca3cf09, 86a6e6e8) and the lock's Automatic
  (579ce8e4); uniform snapshot (a2b01e00, fdca7413, 5754657b's rows in this tree's table); tex_lock (ea206233,
  e5625908, 6c9d3e38); e2b04b85. `simtrace` is an empty inline here (core/diag/prof.h).
- Left out: 57151073 (its hunks land in this tree's own command-copy store; upstream saw the leak only at 1440 on
  Windows) and d1fde76d (no 2e50b6d9 here); the queue-order commits 674af978 / 436de870 (no nvn_qorder.c here).
- Next, on its own: the ASTC write-back cache (8381e246 + bbd47714 + f0529143). Its upload and ASTC hunks fail or
  fuzz against this tree's ASTC path (BC1, its own texpre), and its per-file fsyncs meet the PS5 drive that took 42 s
  for one pipeline-cache save: merged by hand, its writes throttled.
- Later: PGO (ffacd27c), PASS_HAZARDS (c9fd1c87).

### Companions and later fixes (from upstream's own session, 2026-12-02)

- With a2b01e00 / fdca7413: **5754657b** too (the `USNAP_*` rows' order in cfg.c; upstream's CI was red without it).
- With 57151073: **d1fde76d** if this tree has 2e50b6d9 (`OUTPUT_CAP`, a cap that only worked around that leak).
- tex_lock, ASTC write-back, PGO and fps=auto: the sets above are complete; nothing later supersedes them. 9cd7d01e and
  d8151502 only matter with texture prefetch, which is not planned here.
- After 0.1.21, worth a look: **e2b04b85** (a fault racing a trap's release and a new trap retries instead of
  crashing, #1026); 60a6bc4b + 63c58249 (a stalled shader prewarm no longer starves the game, #1031: only if the prewarm
  thread runs at a lowered priority); 3402b462 (#1042: only if the PS5 counts cores as Linux does).
- Plugin API 7 (`game_clock`, `MKW_HACK_CODE_MODS`): draft PR adriadam10/mkw-recomp#1050, not merged; port it when its
  final diff comes. `rt_game_code_mods()` goes in `core/base/host.h`, never `core/boot/gamelib.h`: build.py hashes
  gamelib.h into the game id, and a line there rebuilds every game code library. It also forces `MKWMP_FPS=auto` while
  hacks_lock is held (game.c `fps_setting()`, the menu's row greyed with `UI_MENU_FPS_LOCKED`): that needs the fps=auto
  port above in place first.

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

## 0.1.21 → 0.1.22

Written 2026-12-03 from a read of all 55 commits of `v0.1.21..v0.1.22`. Built for the PS5 from the 1.8.0 dump; 1.9.0
is build-ready only (no 1.9.0 dump on the development PC), and nothing below has run on the console yet.

### Taken

| Commits | What | Files here (`port/`) | Notes |
|---|---|---|---|
| 080a9b9a (#1073) | Mario Kart World 1.9.0 | `recomp/versions.py` (1.9.0 row: build id `f5d2aabbe31e639e`, 206 332 RomFS files, `patches-mkw-190.txt`), `recomp/patches-mkw-190.txt`, `runtime/core/boot/version.c` (the 1.9.0 row, `number = 190`), `version.h`, `runtime/sdk/fs/fs_space.c` (`nn::fs::GetSaveDataSize`, `GetFreeSpaceSize`), `tools/prepare/finddumps.py` (a `.nup`'s version from its `exefs/main` build id), `prepare.py`, `tools/build/build.py` (messages), `runtime/plugin/mkw_plugin.h` (comment), tests `tests/launcher/test_finddumps.py`, `test_setup.py`, READMEs | The patch table is upstream's with this tree's format (original words as `sha256:` prefixes, `MKWMP_*` switches) and this tree's sets: no `display`, `logichz` or `motionbatch` set and no `host_pane_matrix` sites, as in `patches-mkw-180.txt`. The 1.9.0 row has no `display_*` / `pane_matrix_fn` fields (not in this tree's `RtVersion`). The seed set's new inline `sead::Random` (main+0x81ad40) is in. `fs_space.c` registers itself (`HOST_OVERRIDE`, linked into the title like every runtime file); 1.0.0 and 1.8.0 never import those functions, so nothing changes for them |
| (here, with 080a9b9a) | PS5 heap walks on 1.8.0 only | `runtime/platform/ps5_mem.c` | `MKWMP_PS5_HEAP_CENSUS` and `MKWMP_PS5_HEAPFREE` read 1.8.0's main addresses (heap roots main+0x37be5f0, ExpHeap vtable); they now run only when `rt_version()->number == 180`. The texture-pool walks were already 1.8.0-only (`nvn_api_core.c` `agl_tex_pool_note`) |
| 8442c4d9 (#986) | Three more append lists reset by their first invocation alone (trees, bushes and grass that appear and vanish) | `sm86/translate/glsl/first_store.py`, `tests/translator/test_first_store.py` | Changes SPIR-V: the build's translate step reruns |
| 8b764d74 (#1065) | The first-invocation split for indirect dispatches too (scenery list resets) | `sm86/translate/glsl/core.py`, `first_store.py`, `runtime/gfx/nvn/host/gfx.h`, `gfx_shader.c`, `gfx_shader_internal.h`, `gfx_shader_refl.c`, `runtime/gfx/vk/exec/vk_exec_ops.c` (`dispatch_first_store`), `vk_pipe_pairs.c` | Older translated sets keep the direct-only split (`first_store_indirect` in the reflection) |
| 3ae8d80e (#1064) | Mesh compute fallback: scratch, vertex records and the indirect draw sized from the mesh program's declarations, per-primitive attributes kept | `sm86/translate/glsl/core.py`, `head.py`, `runtime/gfx/nvn/host/*`, `runtime/gfx/vk/exec/vk_exec_ops.c`, `vk_exec_draw.c`, `vk_pipeline.c`, `runtime/shaders/mesh/mesh_compact.comp`, `runtime/gfx/vk/spv/mesh_compact_spv.h`, `tools/shaders/extract.py`, `translate.py`, `tests/translator/test_mesh_output.py` | The PS5 draws task/mesh as compute (`vk_mesh_cs.c`). The per-primitive header (`.gsph`) comes from `extract.py`; a set extracted before (the build keeps `build/shaders`) falls back to reading it from the `.code` file, and to the old layout when it is not there |
| 4764d50c (#590) | `MKWMP_AB` splits a race without `MKWMP_SEQ_UNTIL` | `runtime/core/boot/game.c` (`frame_ab_clock_us`), `runtime/core/base/host.h`, `runtime/core/diag/perf.c` | The console's A/B runs set no `MKWMP_SEQ_UNTIL`: before this every frame was A. No `frames.c` / speed line here, so only `rt_ab` follows the new clock |

### Left out

| Commits | Why |
|---|---|
| 080a9b9a's HUD tables (`hud-layouts-190.tsv`, `hud-classes-190.tsv`, `hud_layouts.py`), i18n (`i18n/game`, `i18n/ui`, Hindi fonts), launcher goldens, templates, moderation | No screen-edge HUD (`MKW_HUD_POSITION=edges`) and no `i18n/game` overlay machinery in this tree; UI and desktop-only files |
| 7600d5d3 (#1059) and the `motionbatch` sets | Off unless the device has under 48 KiB of workgroup memory; RADV on the PS5's RDNA2 reports 64 KiB. Taking it would change `patches-mkw-180.txt` and need `build/generated-180` generated again for no change on the console |
| 60a6bc4b, 63c58249, ae411b08, 8b719f16 (#1031 #1041) | AMD's Windows driver never returning some compute programs; this tree's prewarm threads are not lowered in priority and RADV has not stalled |
| 40d4fb99 (#1046) | The stall was SDL's device enumeration on Windows (DirectInput/XInput); the PS5's `SDL_UpdateGamepads` is `scePadRead` per pad (`platform/sdl_ps5.c`) |
| 3402b462 (#1042) | `ps5.c` `plat_cpu_cores` already counts once (`cpu_topology`), not from the calling thread's mask |
| 2c256eb5 | This tree has no render-target reserve |
| 27dd4f0f | No `REPLAY_PAR_DRAW_TIMES` here |
| f36451cc, 62aaac0d, 7f97ef0d, ed99c4d7, d084c39f, 02235a84, 3f77a60c, e88abb3f, f5e813fd | Screen-edge HUD, menu/launcher UI, start screen, desktop boot |
| cb52fde6, 604cb194, 339f4f44, 5dd00bfb, c288217b, 21e503df, 27d610bb, 73271da9, 647d356f, d8151502 | FSR/DLSS on Linux, AppImage, Intel iGPU tiles, Windows CPU sets and crash records, desktop log, `MEM_SPILL`, texture prefetch |
| 6c8bbc7c | No `tools/cpu/lift_game_diff.py` here |
| 61301495, 2e7eb46f, 68b2c84a, 45d138a6, 13375a42, 0cd900fe, 0c7d01b6, e29327bb, 5e9a9cce, 8250da3c, bdd1f65e, d6ad51f7 | Desktop runner, GitHub, git hooks, changelog, roadmap, research notes |
| 7f4161a0 | A 5.1 level trace for a Linux report; the PS5 output is not 5.1 |
| e85f8354, e2b04b85 | Already here |

### Later

- 676e148a (`WW_VOLATILE`, `PRESNAP_PERIOD`): −0.5 to −0.7 ms of write watch a frame on Windows; default off outside
  Windows upstream. Needs the PS5's own write watch (`PS5_WRITE_WATCH`) and an A/B on the console.
- 536af00b (`REC_HANDOVER`): its hunks are in the copy cache (#1007), which this tree replaced with its own copy store.
- 115b3547 (`REPLAY_L3`): the PS5's Zen 2 has two 4-core L3s, the case it helps (−1.5 to −3.6 ms a frame on a 3700X);
  needs `plat_cpu_l3_of` in `platform/ps5.c` and a console A/B against this tree's own thread placement.
- 4a38936c + c6d34431 (`tools/analysis/bin/port_check.py`): checks a port of the patch table and `version.c` to a new
  version off the game (and lists the SDK imports the runtime does not replace, the check that found `fs_space.c`).
  Worth taking when a 1.9.0 dump is on the PC, with this tree's `sha256:` word format.
- 5ac5e1ce (probes of GPU access to frozen imported pages): only if `MKWMP_FREEZE_IDLE` is used on the console.

### 1.9.0 on the PS5: what the build needs

The tree picks the version from the dump: `recomp/versions.py` by `exefs/main`'s build id gives `build/generated-190`
and `patches-mkw-190.txt` (`gen.py`'s defaults), `build.py` bakes `RtGame.version = 190` into the title, and the
runtime takes the 1.9.0 row of `version.c` from it. The PS5 stage script (`build/ps5-install/wsl_stage2.sh`) is still
1.8.0's: its `.nup` path, `game/exefs` kept between dumps, `--gen build/generated-180`, and `build/shaders` /
`build/spirv` / `pipeline-pairs.bin` shared between versions. `build.py` now refuses another version's generated dir
by name (1.8.0 and 1.9.0 have the same modules, so the module check alone let 1.8.0's C through with a 1.9.0 exefs).
For a 1.9.0 dump the script needs: the `.nup` as a parameter; `game/exefs` extracted again when the dump's `main`
differs; `GEN=$(uv run recomp/versions.py --gen-dir game/exefs)`, the `gen` step run when `$GEN/layout.json` is
missing (`gen.py` picks `patches-mkw-190.txt` by itself) and `build.py --gen "$GEN"`; and `extract`, `pairs`,
`translate` and `pack` run again for the new RomFS (a version stamp in `build/` that clears `build/shaders/index.csv`
and `build/pipeline-pairs.bin` when it changes).

## 0.1.22 → 0.1.23

Written 2026-12-04 from a read of all 38 commits of `v0.1.22..v0.1.23`. Built for the PS5 from the 1.9.0 dump; not
run on the console yet.

**The release's performance headline does not reach the PS5.** #1091 (memory priorities and a render-target reserve)
and #1092 (`MKW_MIRROR_FREE`) keep a small *discrete* card's render targets and buffers out of system memory over PCIe
(a 3.5 GB card at 1080p: 50 → 33 ms a frame). The PS5 has one pool of GDDR6 and nothing to spill to: it runs
`memory = import` (no mirrors at all), its texture pool is discrete-only (`vk_default_tex_pool_blocks`), and
`VK_EXT_pageable_device_local_memory` is a Windows/NVIDIA paging hint. The hybrid-CPU frame chain (#1081) is off by
default upstream and the PS5's Zen 2 has no slow cores. What does reach the PS5 is a pipeline-cache change from
0.1.19 this tree had missed, found while taking #1071.

### Taken

| Commits | What | Files here (`port/`) | Notes |
|---|---|---|---|
| 122068a3 (pipeline cache part, from 0.1.19) | The pipeline cache is written only when its size changed | `runtime/gfx/vk/pipe/vk_pipeline.c` (`cache_written`) | Every boot rewrote the 75 MB cache its prewarm had only read, and every exit again: 3.4-42 s of fsynced writes on the PS5's drive (2026-12-02), with gfx_shader's read-backs waiting behind them. Needed before 0d1482ed, which moves the first save into the game's load |
| 0d1482ed (#1071) | The autosave thread starts when the guest does, not at the first present | `runtime/core/boot/boot.c` | What the prewarm compiled is kept even when the start ends before its first frame. This tree's slow-save backoff (a3c1df3) still applies |
| 37a62f5d (#1090) | The zero stand-ins made once, under a lock | `runtime/gfx/vk/exec/vk_exec_view.c` | RADV faulted when two recording threads made them at once |
| 23ec0a90 (#950, #1103) | A failed overlay buffer allocation skips a frame instead of mapping freed memory | `runtime/third_party/imgui/backends/imgui_impl_vulkan.cpp`, `runtime/ui/menu/menu.cpp`, `runtime/third_party/README.md` | Buffers start at 1 MiB (4 of them here, not 9: no frame generation), failed calls logged. The PS5 runs under `gpu_mem_limit`, where such an allocation can fail |
| c275521d (#1068) | An untrapped fault names the access, the faulting code and the stack top | `runtime/core/memory/memory.c` | `ps5_mem.c` already sets `plat_fault_pc` / `plat_fault_ret`; `ps5_sys.c` has `plat_module_of` |
| 7612881f | `MKWMP_ROMFS_PATCHES=0` no longer skips the resolution overlay | `runtime/sdk/fs/romfs.c` | |

### Left out

| Commits | Why |
|---|---|
| d48f47b3 (#1091), 7f826d2c (#1092), 79c6f0c2 | Discrete-GPU VRAM pressure; see above. No mirrors under `memory = import`, no texture pool on the PS5 |
| 78e67368, e955dc55, eb283e8a (#1081) | Hybrid CPUs (P/E cores); off by default upstream |
| 4d1bc2d2 (#1081) | Linux power-profiles-daemon |
| 923b5464 (#1084, #1067) | AMD's Windows driver never finishing compute programs; left out with #1031 in 0.1.22 |
| 596e5bbb, a1e946d4 | The split-screen line reads a shadow-map census (`MKW_SHADOW_DRAWS`) this tree does not have; issue bot |
| 1a28605b, fd7ae064 (#1077) | The setup's extracted game folder kept 1.8.0 files of the same size; the PS5 reads the RomFS from the `.nup` itself, and `build.sh` re-extracts `exefs` when the `.nup` changes |
| 32b461b5 | nvdisasm's stray byte on Windows; the PS5 build runs `spec.py` on Linux |
| fde0a09e, 4d8d907e | 2880p: the PS5 renders 1080 |
| f6f7cc21, 5f7c6118, f415ecf7, 21db6a22, c8f12eb2 | Start screen, launcher, RecompLauncher saves: no launcher on the PS5 |
| 10cb8b17, 104a226d | Screen-edge HUD, not in this tree |
| 0b3f7404, 5880b449 | Windows compiler warnings, CI |
| e762c9bc, d9ced41f, b9642c0a, ab451c6c, 9a559dab, cdc36bd9, 07d4e285, a5ecd773, 09849d0c | Changelog, GitHub signatures, docs |
