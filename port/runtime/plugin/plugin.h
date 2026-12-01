// Native plugins of the enabled mods (plugin.c; the API they get: mkw_plugin.h).
#pragma once
#include "mkw_plugin.h"

#ifdef __cplusplus   // (Port World) C++ callers too (ui/pages/settings.cpp, ui/overlay)
extern "C" {
#endif

void plugins_load(void);          // before ldr_load: each enabled mod's plugin/ libraries, their mkw_plugin_init
void plugins_game_loaded(void);   // after ldr_load, before hostfn_seal: the plugins' on_game_loaded callbacks
void plugins_started(void);       // after hostfn_seal: no more address overrides
void plugins_exit(void);          // (Port World) the game ends normally: the plugins' on_exit callbacks, once
// (Port World) the mods' tabs of the settings (MkwPluginApi.settings_tab): none here; for ui/pages/settings.cpp
int plugins_tab_count(void);
const char *plugins_tab_title(int i);
void plugins_tab_draw(int i, float scale);
void plugins_tab_shown(int i);
int plugins_count(void);               // (Port World) the plugins that started (the native overlay's Mods tab)
const char *plugins_mod_name(int i);   // ... their mods' names

// (Port World) Plugins compiled into the executable (tools/build/build.py --plugin): the generated builtin_plugins.c
// holds the table, ended by an entry with a NULL name (an empty table in a build without any). init is the plugin's
// mkw_plugin_init under the name the build gave it.
typedef struct {
    const char *name;     // its mod's name: mods/<name> is its folder, PW_MODS names it
    MkwPluginInit init;
    void *ui_init;        // its mkw_ui_init (mkw_ui.h MkwUiInit), NULL when it has none
} PwBuiltinPlugin;
extern const PwBuiltinPlugin pw_builtin_plugins[];

// The plugins' overlay drawings (plugin_overlay.cpp): registered and switched by the API, laid out by ui/menu/menu.cpp
int plugin_overlay_add(MkwOverlayFn fn, void *user);   // 0 when full
void plugin_overlay_show(MkwOverlayFn fn, int on);
int plugins_overlay_wanted(void);                       // one is on: the overlay lays out a frame
void plugins_overlay_draw(float width, float height, float scale);   // in the current ImGui frame
// (Port World) mkw-recomp version 5's textures of a plugin (texture_create ...), as anarqz/mkw-recomp's plugin.h
// declares them: what the "ui" extension draws a mod's pictures with (plugin/ui_ext.c, ui/shell/registry.c).
// Refused for now (0): a mod's page draws without its pictures (an avatar shows its initials).
uint32_t plugin_texture_create(int w, int h, const uint8_t *rgba, int row_bytes, int flags);
int plugin_texture_update(uint32_t handle, const uint8_t *rgba, int row_bytes);
void plugin_texture_destroy(uint32_t handle);

#ifdef __cplusplus
}
#endif
