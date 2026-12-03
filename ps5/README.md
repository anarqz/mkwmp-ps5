# ps5/

The console-specific part (phases 3 to 7 of the roadmap, `docs/ROADMAP.md`): cross build, `sce_sys/`, packaging,
deployment and test tools. The platform layer itself lives inside the port: `port/runtime/platform/ps5*.c`.

Licence of anything written here using Longshot PS5 or PS5_Vulkan as a template: GPL-3.0-or-later.

## Pinned revisions

| Piece | Revision | Source |
|---|---|---|
| mkw-recomp (`port/`) | `v0.1.13`, commit `bd367ee27338` | imported on 2026-11-16 with `git archive` from `work/refs/mkw-recomp` |
| PS5_Vulkan | `7f492b4c` | `work/refs/ps5-vulkan`; the one Longshot PS5 uses |
| PS5_Mesa | `0f86253f674c425052948eb3cb116c81e646a734` | pinned by PS5_Hookshot beta.2 (`work/refs/ps5-longshot/ps5/README.md`) |
| PS5_PayloadSDK | `55a2de04e3364f0a6c8d6c337dc95436cf091ef0` | same |
| ps5-payload-dev/sdk | `v0.42` (prospero-clang 18, lld) | PS5_Vulkan's README |

## Updating `port/` to a new mkw-recomp version

1. `git -C work/refs/mkw-recomp fetch --tags && git -C work/refs/mkw-recomp checkout <version>`.
2. Save our changes to `port/` as a patch: `git diff <commit of the previous import> -- port > work/reports/port_local.patch`.
3. Replace `port/` with `git -C work/refs/mkw-recomp archive <version> | tar -x -C port` (with `port/` empty), reapply the patch, resolve conflicts.
4. Repeat the phase 1 and phase 5 checks and record the version in this table and in the log.

Rule: our additions to `port/` go in **new files** whenever possible (`ps5*.c`, the build's `ps5` target), and changes to
mkw-recomp's files stay small and marked with `/* (ps5) … */`, so that this step stays cheap.
