<p align="center"><img src="docs/images/mkwmp-logo.png" alt="MKWMP" width="360"></p>

<h3 align="center">MKWMP on the PlayStation 5: Mario Kart World, recompiled, with online play.</h3>

MKWMP-PS5 runs Mario Kart World natively on a PS5, with [MKWMP](https://github.com/anarqz/mkwmp) built in to take it
online, on Nextendo Network or on community MKWMP servers.

It is a static recompilation, not an emulator: the game's code is translated ahead of time into a native PS5 program
([mkw-recomp](https://github.com/adriadam10/mkw-recomp)'s recompiler and runtime), and its graphics run on Vulkan
through RADV. On the home screen it is a regular title called **MKWMP**.

**No game files are included, and nothing of the game is ever downloaded.** You build it on your own computer from your
own, legally obtained and already decrypted copy of the game. No keys, no firmware, no Sony SDK files.

> Experimental. For research and personal use on your own console. A package you build is made from your copy of the
> game: never share it.

## What it does

- **The whole game on the console**: menus, Grand Prix, races, at up to 60 fps on an original PS5. `fps = auto` keeps
  the game's speed when a frame runs long.
- **Online play**: MKWMP is linked into the title, so online races, the lobby and the Nextendo Network sign-in work
  from the console itself. While you are online the frame rate setting stays on Automatic, as online play needs.
- **Game versions 1.8.0 and 1.9.0**: the build reads the version from your copy and makes the title for it. Online,
  1.8.0 and 1.9.0 players race in separate rooms.

## What you need

- A PS5 that runs homebrew titles with **ShadowMountPlus**, an FTP server on the console (e.g. ftpsrv) to copy files.
- Your own copy of **Mario Kart World 1.8.0 or 1.9.0** as a single `.nup` file (about 22 GB).
- A computer to build on: Windows 10/11 with **WSL** (Ubuntu 24.04), or a Linux PC. About 16 GB of RAM and 120 GB of
  free disk space.

## Build

The simplest way is the **MKWMP-PS5 Builder** window ([`builder/`](builder/README.md)): on Windows double-click
`builder/MKWMP-PS5 Builder.bat` (it needs [Python 3](https://www.python.org/downloads/)), on Linux run
`./builder/mkwmp-ps5-builder.sh`. It checks and sets up the build tools (WSL with Ubuntu 24.04 on Windows, the PS5
toolchain), builds the package from the `.nup` you choose, and installs it on your PS5 (below).

Download the repository with its submodule (`git clone --recurse-submodules https://github.com/anarqz/mkwmp-ps5.git`):
GitHub's "Download ZIP" leaves the `mkwmp/` folder empty.

Or from the command line, in the WSL (or Linux) terminal, as root:

```bash
git clone --recurse-submodules https://github.com/anarqz/mkwmp-ps5.git
cd mkwmp-ps5
bash ps5/build/toolchain.sh                         # once: the PS5 toolchain (about an hour)
bash ps5/build/build.sh "/path/to/Mario Kart World.nup"   # the title, for your copy's version
bash ps5/package/make_ffpkg.sh                      # the package: port/build/ps5-install/package/PPSA99180.ffpkg
```

From Windows, the clone can live on the Windows drive (`/mnt/c/...` in WSL): the build copies the tree to `/work` on the
Linux disk, where it runs much faster. A later build redoes only what changed; a `.nup` of another version rebuilds the
game code and the shaders for it.

## Install

With the builder: in step 3, type your PS5's IP address (ShadowMountPlus and an FTP server such as ftpsrv running on
the console, port 2121), close the game on the PS5 and press **Install**. It copies the package and your `.nup` to the
places below, with progress, and can be cancelled and resumed. It never deletes anything on the console: an older
folder install of the title, or another `.nup`, is moved aside to a backup folder when you agree. Then restart
ShadowMountPlus (or the console) and start **MKWMP** from the home screen.

By hand, with any FTP client:

1. Copy `PPSA99180.ffpkg` to the folder ShadowMountPlus scans (e.g. `/data/homebrew/`).
2. Put your `.nup` in the title's data folder, `/data/homebrew/PPSA99180/mkwmp/` (any file name). The package does not
   carry the game: it is only the title, the game code and the translated shaders (about 1.5 GB).
3. Let ShadowMountPlus register it and start **MKWMP** from the home screen. Your saves, settings (`mkwmp.ini`) and logs
   stay in the data folder; a data folder of the earlier PortWorld or KartWorld builds (`mkwps5/`) is renamed to
   `mkwmp/` on the first start.

[`ps5/package/README.md`](ps5/package/README.md) has the details, and [`ps5/build/install.sh`](ps5/build/README.md) a
folder install over FTP for development.

## What is in this repository

| Folder | |
|---|---|
| `port/` | mkw-recomp's recompiler, runtime (NVN2 → Vulkan, services) and shader translator, with the PS5 platform layer (`port/runtime/platform/ps5*.c`) |
| `mkwmp/` | [MKWMP](https://github.com/anarqz/mkwmp), a git submodule: the online mod the title links in (`native/probe`) |
| `ps5/build/` | The build: toolchain, title, staging and FTP install |
| `ps5/package/` | The `.ffpkg` package |
| `ps5/` (rest) | The PS5 toolchain recipe, link script, title files (`sce_sys/`), RADV patches and settings (`mkwmp.ini.ps5`) |
| `tools/` | Measurement tools used during development |

Upstream changes are brought in by hand: [`port/docs/project/upstream-0.1.21.md`](port/docs/project/upstream-0.1.21.md)
lists what was taken from each mkw-recomp release (now up to 0.1.22) and why.

## Credits

MKWMP-PS5 is built on **[PortWorld-PS5](https://github.com/elmonomalvad0/PortWorld-PS5)** by elmonomalvad0, the native PS5
port of mkw-recomp: the PS5 platform layer, toolchain and title come from it. The game's recompilation is
**[mkw-recomp](https://github.com/adriadam10/mkw-recomp)** by Adrià and its contributors. Online play is
**[MKWMP](https://github.com/anarqz/mkwmp)**.

They build on, or studied: totk-pc-recomp, LAS Recomp, MacNativeGames, Savage Wind Recomp, SkyboundTotk, Ryujinx,
nxnative, Pit Stop, PS5_Vulkan, Longshot, Hookshot, PS5_MihawkGen, Eden, Eglantine, EglantinePS5, ProsperoEden, AnyPS5,
KytyPS5, OpenAGC, OpenProspero AGC, openagc-psbc and ps5-agc-gears. Thank you to all of them.

## License

GPL-3.0-or-later as a whole ([`COPYING`](COPYING)); every file keeps its own license, see [`NOTICE`](NOTICE).

Mario Kart World, Nintendo Switch and Nintendo Switch 2 are trademarks of Nintendo. PlayStation and PS5 are trademarks of
Sony Interactive Entertainment. This project is not affiliated with or endorsed by either.
