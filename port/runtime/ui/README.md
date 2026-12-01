# runtime/ui

Menu (F1) and performance overlay (F10) with Dear ImGui, drawn on the present path (`gfx_present.c`), and the start
screen, before the game. Every subfolder with headers is on the include path (`tools/build/build.py`): `#include` goes
by name.

| Folder | Contents |
|---|---|
| [menu/](menu/README.md) | Menu core, look, settings tabs and rows, control remapping |
| [launcher/](launcher/README.md) | Start screen and setup of the game files |
| [glyphs/](glyphs/README.md) | Button icons matching the controller, in the game and in the menu |
| [kit/](kit/README.md) | (Port World) The native UI's widget kit, from anarqz/mkw-recomp's `native-ui`: the MKWMP launcher's look drawn on a Dear ImGui draw list, for the overlay that brings that UI to the console |
| [overlay/](overlay/README.md) | (Port World) The native UI's in-game overlay, from anarqz/mkw-recomp's `native-ui`: Game, the mods' tabs, Settings and Mods in the kit's look, in the menu's place (`PW_UI=native`, the default), the mods' toasts, and the game's text entry on the kit's keyboard |
| [shell/](shell/README.md) | (Port World) What the overlay draws with: the UI registry of the mods' pages, a mod's page, toasts, the look, the input |
| [pages/](pages/README.md) | (Port World) The native UI's Settings page, over PortWorld's own settings |
| `fonts/` | Roboto (Apache-2.0), Nunito (SIL OFL 1.1, the kit's) and Noto Sans Arabic / Devanagari (SIL OFL 1.1, the native UI's for those menu languages), licenses next to them |
