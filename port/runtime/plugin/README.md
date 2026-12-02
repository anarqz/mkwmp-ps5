# runtime/plugin

Native plugins: shared libraries a mod ships in its `plugin/` folder (`mods/<mod>/plugin/*.so` on Linux, `*.dll` on
Windows), loaded at start when the player has the mod enabled on the Mods page (or with `--mod <name>`), before the
game code loads. The API is generic: overrides by symbol and by guest address, a callback once the game is loaded,
calls into guest code, notices and a drawing of its own over the picture; what a plugin does with them is its own
business, and nothing of it lives in this repo. The software keyboard's number pad is the runtime's
(`ui/menu/text_entry.h`), so a plugin needs no text entry of its own.

| File | What it is |
|---|---|
| `mkw_plugin.h` | The API, version 2: the one header a plugin includes (it links against nothing of mkw-recomp). Rules for threads, guest memory and what each hook may do are in its comments. (Port World) Its table is laid out as mkw-recomp's version 7, field for field, so a plugin built against that header runs here: versions 1 and 2 are filled (the player, the language, the mod's settings, `on_exit`), with version 6's `hacks_lock` (`core/hacks/lock.c`) and `extension` (`"ui"`: `ui_ext.c`), and version 7's `game_clock` and `MKW_HACK_CODE_MODS` (mkw-recomp #1050); the other later entries are NULL until this runtime has them |
| `mkw_ui.h` | (Port World, from anarqz/mkw-recomp's `native-ui` at `1e8bfb49`) The `ui` extension, version 1: the header a plugin with pages includes. `MkwUiApi`, got with `MkwPluginApi.extension("ui", 1)` or through the plugin's `mkw_ui_init`: pages, overlay tabs, toasts, questions and texts, drawn by the runtime in the native UI's look ([ui/overlay](../ui/overlay/README.md)) |
| `ui_ext.c`, `ui_ext.h` | (Port World, from anarqz/mkw-recomp) That extension's runtime side: one `MkwUiApi` per plugin, every struct read by its size and every id and string checked before it reaches the UI registry (`ui/shell/registry.c`); started in the game (`plugin.c`: `extension`, and after `mkw_plugin_init` the plugin's `mkw_ui_init`, by symbol for a library, from the table for a built-in plugin: `ui_ext_game_init_fn`). A mod's callbacks run guarded (`plat_guard_run`): a fault closes that mod's pages, not the game (`PW_OVERLAY_GUARD=0` leaves them unguarded, to debug one). Its data folder, `open_url` (the console's browser) and the clipboard |
| `mod_text.c`, `mod_text.h` | (Port World, from anarqz/mkw-recomp) A mod's own texts: the catalogs it ships as `mods/<mod>/i18n/<lang>.json`, looked up in the menu language, then its base language, then English; every size bounded where it enters |
| `mod_settings.c`, `mod_settings.h` | (Port World, from anarqz/mkw-recomp) A mod's settings per player, `<player folder>/mod-settings/<mod>.ini`: the store behind `setting_get` / `setting_set` |
| `plugin_overlay.cpp` | The plugins' drawings over the picture (`overlay_set`, `overlay_show`): rectangles and text on ImGui's background list in the menu overlay's frame, under the menu, the number pad and the notices |
| `plugin.c`, `plugin.h` | The loader: each enabled mod's `plugin/` libraries, their `mkw_plugin_init`, the API table, the game-loaded and exit callbacks. A plugin that declines or fails to load is logged and shown to the player in a box. (Port World) Also the built-in plugins: an outside project's plugin compiled into the executable (`tools/build/build.py --plugin DIR`, which writes the table `builtin_plugins.c`), for the PS5, which loads no libraries. Started like a library of `mods/<mod>/plugin/` with the same table and folder, always and before the mods `PW_MODS` names (a built-in plugin is part of the title: MKWMP's online play must not go off when a player lists a romfs mod) |

How the hooks reach the game: an override by symbol goes in as the loader binds the modules (`core/boot/loader.c`,
the game's own definition kept as its original); an override by address empties the function's slot of the dispatch
table (`cpu/dispatch.c` `rt_dispatch_override`), so every indirect call to it lands in the plugin, while direct calls
inside translated code stay direct. The test is `tools/plugin/probe.sh` (`build/mkw --probe-plugin`).
