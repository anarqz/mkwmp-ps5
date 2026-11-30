<p align="center"><img src="docs/images/portworld-logo.png" alt="PortWorld-PS5" width="256"></p>

# PortWorld-PS5

A native PlayStation 5 port of **Mario Kart World** (Nintendo Switch 2, version 1.8.0). It is a static recompilation, not
an emulator: the game's code is translated ahead of time into a native PS5 program, and its graphics run on Vulkan
through RADV.

**No game files are included, and nothing of the game is ever downloaded.** You build it on your computer from your own
legally obtained copy. No keys, no firmware, no Sony SDK files.

![Racing on a PS5](docs/images/race-1.jpg)

> Experimental. For research and personal use on your own console.

## Where it stands (November 2026)

**Version 0.78, beta.** In development since 3 November 2026 (about four weeks so far), with more than 550 test
runs on the console.

The goal is the same quality as the original console, 1:1, at 60 frames per second: same picture, same
behaviour, nothing downgraded. It is not there yet, and you will notice it:

- **Hitches.** Some frames still take too long, so the game stutters now and then (about 56 fps on average while
  racing, short of the 60 fps target).
- **Glitches, mostly at the beginning.** Brief flickers of ground or grass, and now and then a larger graphical glitch,
  show up especially in the first minutes of a session.
- **Known bugs:** the karts' smoke (exhaust and drift) is missing, and the skid marks on the ground do not look right.
  There is also a short sound cut when the game starts.

We are working on all of them. What already works:

- Boots, menus, Grand Prix and races play on a PS5.
- Grand Prix sessions of 40–87 minutes without running out of memory.
- Full picture quality: 2560×1440, presented as is.
- Full texture quality: every texture in BC7, no lower-quality formats, no size caps, nothing trimmed.

![Racing on a PS5](docs/images/race-2.jpg)

## What the port is good at

- **Fidelity first.** The original's look and behaviour are the baseline. Nothing is downgraded to save memory or time.
- **Long sessions.** It is built and measured to stay stable for hours of play.
- **Native on the console.** No emulation layer and no Linux: it runs as a regular PS5 title.

## Goals

- Hours of play with no flicker, no hitches and no errors, 1:1 with the original at 60 fps.
- Then, on top of that: higher resolutions, higher frame rates, frame generation, and local network play.

## What you need

**Console**
- A PlayStation 5 with **kstuff-lite 1.07 or newer** and **ShadowMountPlus 1.7 or newer** running.
- Any model (original, digital, Slim, Pro) on a system software version where those run. Tested on an original-model
  PS5; Slim and Pro not yet.
- About **30 GB** free on an extended-storage drive or a USB drive (exFAT: the package is a single 28 GB file).

**Computer** (to build it once from your own copy), one of:
- **macOS** on Apple silicon (`.dmg`),
- **Linux** x86-64 (`.tar.gz`, portable: nothing to install),
- **Windows** 10/11 x86-64 (`.zip`, portable: extract it with `tar -xf` or Explorer and run `PortWorldPS5Builder.exe`),

with about 6 GB of free RAM and 70 GB of free disk space (the package is built beside your copy of the game), and your own, legally obtained and already decrypted copy of
the game, **version 1.8.0**, as a single `.nup` file. The three builders produce exactly the same package from the same
`.nup`, byte for byte.

Translating the shaders needs NVIDIA's SM86 instruction specification (`instructions.json`), which cannot be
redistributed: on Linux and Windows it is generated from `nvdisasm` (`port/sm86/spec/spec.py`); on macOS, point the
builder to one made on another computer.

## How to install

1. Download the builder for your system from the releases, open it, pick your `.nup` and an output folder. It
   produces **one file, `PPSA99180.ffpkg`, with everything inside**: the title, your game, its code, the translated
   shaders and the player settings (about 28 GB). It is made from your own copy: never share it.
2. Copy `PPSA99180.ffpkg` to a folder ShadowMountPlus scans (for example `/mnt/ext1/homebrew/`, or a USB drive
   formatted as exFAT).
3. Let ShadowMountPlus mount it and start Port World from the home screen. Nothing else to copy: on its first start
   the game makes its own data folder for saves and logs (`/mnt/ext1/homebrew/PPSA99180/mkwps5/`).

The menu shows the version (v0.78). The builder can still make the older layout (`--format folder`: a `PPSA99180/`
folder plus `usb_mkwps5/` and your `.nup` copied by hand).

The package is built for playing: no test tools, autopilot, probes or extra logging are included. The builder refuses
to package a configuration that carries any of them.

### Always the latest version

The builder updates itself to the latest version of the port. Each time it opens (and before each build) it looks at
this repository's releases for the newest **kit** (`kit.json` plus `portworld-kit-<version>.tar.zst`: the PS5 runtime,
already compiled, and the link recipe) and, if it is newer than the one it has, downloads it and checks it before use:

1. the ed25519 signature of `kit.json` (only kits signed by this project are accepted);
2. the SHA-256 of the download;
3. the SHA-256 of every file in the kit against its manifest.

Without a connection, or if anything fails, it keeps using the newest kit it has already checked, and says so. If a
new version needs a newer builder, it tells you where to download it. A damaged kit (for example, an extraction cut
short) is detected before building, with a clear message. Command line: `--update` only updates, `--no-update` skips
the check.

## What is in this repository

| Folder | |
|---|---|
| `port/` | The recompiler, runtime (NVN2 → Vulkan, services) and shader translator, with the PS5 platform layer |
| `ps5/` | The PS5 toolchain container, link recipe, title files and RADV patches |
| `tools/` | Measurement tools used during development |

The builders (macOS, Linux, Windows) are published only as downloads in the releases.

## Build toolchain

- Linux ARM container (Docker, Colima on macOS) that cross-compiles for the PS5 (x86-64, Zen 2).
- Clang/LLVM 18 with the PS5_Vulkan compiler wrapper, and the PS5 payload SDK.
- RADV (Mesa) built for the PS5 as the Vulkan driver.
- Python 3 tools and Ninja for the generator, shader translator and build.

## References

Projects this work builds on or has studied: mkw-recomp, totk-pc-recomp, LAS Recomp, MacNativeGames, Savage Wind Recomp,
SkyboundTotk, Ryujinx, nxnative, Mario Kart World: Pit Stop, PS5_Vulkan, Longshot, Hookshot, PS5_MihawkGen, Eden,
Eglantine, EglantinePS5, ProsperoEden, AnyPS5, KytyPS5, OpenAGC, OpenProspero AGC, openagc-psbc and ps5-agc-gears.
Thank you to all of them.

## License

GPL-3.0-or-later as a whole ([`COPYING`](COPYING)); every file keeps its own license, see [`NOTICE`](NOTICE). The
builder lists the third-party tools it carries in `THIRD_PARTY_NOTICES.txt`.

Mario Kart World, Nintendo Switch and Nintendo Switch 2 are trademarks of Nintendo. PlayStation and PS5 are trademarks of
Sony Interactive Entertainment. This project is not affiliated with or endorsed by either. The screenshots are our
own captures of the port running, shown to document its state.
