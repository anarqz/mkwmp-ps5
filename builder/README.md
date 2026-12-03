# builder

**MKWMP-PS5 Builder**: a small window that builds the MKWMP package from your own copy of the game and installs it on
your PS5, without a terminal. It runs the same scripts as the command-line build (`ps5/build/toolchain.sh`,
`ps5/build/build.sh`, `ps5/package/make_ffpkg.sh`) and copies the files to the console over FTP.

**For players: `MKWMP-PS5-Builder.exe`**, one file from the releases. Double-click it: nothing else to download or
install by hand (no Python, no git). It carries the source of its own version and unpacks it once into
`%LOCALAPPDATA%\MKWMP-PS5\source-<version>`, where the build runs and the package is written.

| File | |
|---|---|
| `build_exe.ps1` | Makes `dist\MKWMP-PS5-Builder.exe` (PyInstaller, one file) from the committed state of this repo and the `mkwmp/` submodule: `powershell -ExecutionPolicy Bypass -File builder\build_exe.ps1`. Needs Python 3; installs PyInstaller and Pillow for the user if missing |
| `MKWMP-PS5 Builder.bat` | From a checkout on Windows: double-click it. Needs [Python 3](https://www.python.org/downloads/) (default install options) |
| `mkwmp-ps5-builder.sh` | Linux: `./builder/mkwmp-ps5-builder.sh` (or with `sudo`). Needs `python3-tk` |
| `mkwmp_ps5_builder.py` | The tool itself: Python standard library only, nothing to install with pip |
| `tests/` | `python3 -m unittest discover -s builder/tests` |

## The three steps

1. **Build tools**: checks WSL and Ubuntu 24.04 (Windows), the MKWMP source (`mkwmp/` submodule), the PS5 toolchain
   and the free disk space, and offers what is missing: installing Ubuntu 24.04 in WSL (asks for administrator
   rights; Windows may need a restart), getting the submodule with git, and setting up the build tools (once, about an
   hour).
2. **Build the package**: choose your `.nup` (Mario Kart World 1.8.0 or 1.9.0, about 22 GB) and press Build. The bar
   follows the build's steps and shows the game version it found; a first build takes 30 to 60 minutes, later ones a
   few minutes. The result is `port/build/ps5-install/package/PPSA99180.ffpkg` (about 1.5 GB) in the source folder
   (the checkout, or the `.exe`'s unpacked source); the window's "Open folder" shows it.
3. **Install on your PS5**: with ShadowMountPlus and an FTP server (e.g. ftpsrv, port 2121) on the console, type its IP
   address, test the connection and press Install. Close the game on the PS5 first.
   - `PPSA99180.ffpkg` goes to `/data/homebrew/`, your `.nup` to `/data/homebrew/PPSA99180/mkwmp/`.
   - Uploads show their progress and can be cancelled: pressing Install again continues where they stopped (a file
     already there is skipped). The `.nup` takes about 35 minutes over a home network.
   - Nothing on the console is deleted. An older folder install of the title (`eboot.bin`, `sce_sys/`, `sce_module/`)
     is moved to `PPSA99180/folder-install-backup/`, and another `.nup` in the data folder to `mkwmp/backup/`, each
     only when you say yes. Your saves and settings in `mkwmp/` are never touched.
   - Then restart ShadowMountPlus (or the console) and start **MKWMP** from the home screen.

A package that is already built can be installed straight from step 3.

## Notes

- On Windows the build runs in the WSL distro `Ubuntu-24.04` as root; on Linux the scripts run with `bash` as root (the
  tool asks for your password with `pkexec` when it is not started as root).
- The last `.nup`, the PS5 address and which package was uploaded where (to resume it safely) are remembered in
  `%APPDATA%\MKWMP-PS5\builder.json` (Windows) or `~/.config/mkwmp-ps5/builder.json` (Linux).
- The tool talks to nothing but your PS5's FTP server. The build itself downloads its packages and toolchain, as the
  command-line build does.
- `python3 builder/mkwmp_ps5_builder.py --selftest` builds the window without showing it, runs the step-1 checks,
  prints them and exits.
