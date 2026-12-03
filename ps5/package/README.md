# ps5/package

(MKWMP) The MKWMP package: the title as one `.ffpkg` image for ShadowMountPlus, with your `.nup` beside it.

| File | What it does |
|---|---|
| `make_ffpkg.sh` | Builds `port/build/ps5-install/package/PPSA99180.ffpkg` (a UFS2 image, `makefs`) from the staged title of the last build: `eboot.bin`, `sce_sys/`, `sce_module/`, the game code's `exefs/`, the translated shaders (`spirv/`), `pipeline-pairs.bin`, the mod's files (`mods/`) and the player settings (`mkwmp.ini`, seeding a missing one). Not the game: the `.nup` stays beside it |

The package is made from your own copy of the game: it is for you only. Never share it.

## Install

1. Build the title (`port/build/ps5-install/wsl_rebuild_title.sh`, or `wsl_stage2.sh` + `wsl_stage_out.sh`), then in
   the WSL build distro: `REPO=/mnt/c/.../PortWorld-PS5 bash ps5/package/make_ffpkg.sh` (strip the CRLFs first when it
   runs from a Windows checkout).
2. Copy `PPSA99180.ffpkg` to the folder ShadowMountPlus scans (`/data/homebrew/`, or `homebrew/` on an extended or
   USB drive).
3. Put the game's `.nup` (any name) in the data folder: `<that homebrew>/PPSA99180/mkwmp/`. The title finds the one
   there. Saves, logs, the Nextendo link and the caches live in that folder too.
4. Start MKWMP from the home screen.

Updating: copy the new `PPSA99180.ffpkg` over the old one. The `.nup` and the data folder stay; the package's
`pipeline-pairs.bin` and mod files are copied into the data folder when they changed.

Coming from a folder install in `<homebrew>/PPSA99180/`: delete its `eboot.bin`, `sce_sys/` and `sce_module/` (so
the title is not registered twice) and keep `mkwmp/`: the package uses it as its data folder.
