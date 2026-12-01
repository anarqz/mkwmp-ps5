# runtime/ui/pages

(Port World) From anarqz/mkw-recomp's `native-ui` at `1e8bfb49`: the native UI's Settings page, which the in-game overlay ([ui/overlay](../overlay/README.md)) shows with PortWorld's own settings, replayed from the menu's (`ui/menu/settings_tabs.cpp`'s recorder), and what it shares with the other pages. The start screen's other pages are not brought over.

| File | What it is |
|---|---|
| `pages.h` | The contract: what a page gets from the shell and the page functions |
| `pages_titles.cpp` | `pages::title`: the translated header title of every page id (NULL for a mod's own page and unknown ids) |
| `pages_layout.h` | What the pages above share: the content column, scroll helpers, cards in a tone, wrapped text measured before it is drawn, a progress bar, a state line |
| `pages_env.h` | What their glue asks the machine: the program's folder, the releases' repository, opening a link |
| `settings_rows.h`, `settings_rows.cpp` | The settings rows without drawing: a row of the settings recorder (`ui/menu/option_rows.h` `OptSink`, `MkwSettingRow`) copied into strings of its own, the value a press sends (toggle, choice, slider with or without an automatic value, binding), and which rows a page shows (a row that depends on another setting is hidden until it applies, a locked one stays greyed with its reason, a heading with nothing left under it goes) |
| `settings_view.h`, `settings_view.cpp` | The Settings frame, `[sidebar \| rows]`, over a `SettingsSource`: the tabs in the sidebar (the focus selects, LB / RB step), the shown tab's rows with the kit's row widgets, the dot of a changed value, "after restart" in the game, the reset's question, a binding's capture |
| `settings.cpp` | `pages::settings`: the source over the runtime (`settings_tab_record` replays each tab and applies a change as the menu's row does; `opt_save_tick` writes mkw.ini), plus the mods' tabs of the in-game menu (`MkwPluginApi.settings_tab`), which draw through Dear ImGui in a window over the pane |
