# ps5/build

How the MKWMP PS5 title is built from your own copy of the game, on a Linux machine (WSL Ubuntu 24.04 on Windows, as
root). The repository's root [README](../../README.md) walks through it.

| File | |
|---|---|
| `toolchain.sh` | Once: the packages, a Python venv and the PS5 toolchain in `/tc` (`ps5/toolchain/setup.sh`) |
| `build.sh` | `build.sh <your .nup>`: the game version from the `.nup` (1.8.0 or 1.9.0), its game code, the translated shaders, the MKWMP mod from the `mkwmp/` submodule, the title linked and staged in `port/build/ps5-install/PPSA99180` |
| `stage.sh` | Called by `build.sh`: lays the build out as the console's folder install (title + `mkwmp/` data folder) |
| `install.sh` | Development: uploads the staged folder install over FTP (`MKWMP_FTP_ONLY=title` for a rebuild) |

The package for players is made after `build.sh` by [`ps5/package/make_ffpkg.sh`](../package/README.md).
