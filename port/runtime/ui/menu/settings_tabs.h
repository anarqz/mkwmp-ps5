// The settings pages (ui/menu/settings_tabs.cpp): the tab bar and the rows of each tab, for the in-game menu and the start
// screen. ImGui's thread only.
#pragma once
#include <vulkan/vulkan.h>

// The players' tabs first; Advanced (testing and troubleshooting) and Hacks last, drawn dim.
#ifdef __PROSPERO__   // (Port World, 2026-11-19) no Screen page: the aspect ratio is fixed (16:9), HDR is in Graphics
enum { TAB_GRAPHICS, TAB_CONTROLS, TAB_GENERAL, TAB_HACKS, TAB_COUNT };   // no Advanced page (developer settings), no Sound page
#else
enum { TAB_SCREEN, TAB_GRAPHICS, TAB_SOUND, TAB_CONTROLS, TAB_GENERAL, TAB_ADVANCED, TAB_HACKS, TAB_COUNT };
#endif
// (Port World) the first of the testing tabs, drawn dim (the menu's tab bar, the native UI's Settings page)
#ifdef __PROSPERO__
#define SETTINGS_TAB_DIM TAB_HACKS
#else
#define SETTINGS_TAB_DIM TAB_ADVANCED
#endif

void settings_list_gpus(VkInstance inst);   // once: the Vulkan devices the Screen tab offers (PW_GPU_INDEX)
void settings_select(int tab);              // that tab at the next layout
void settings_opened(void);                 // the pages were (re)opened: the first row takes the cursor
void settings_opened_menu(void);            // the in-game menu opened: no row takes the cursor, "Continue" does
bool settings_modal(void);                  // a confirmation or a key capture is open: B and Esc are its own
void settings_tabs(float scale, float bottom);   // the tab bar and the shown page; bottom: height kept below it
bool settings_back_used(void);             // B this frame went from a page back to its column (the menu stays open)
int settings_side_button(void);            // the column's cursor on a bottom button: 1 "Continue", 2 "Quit game", 0 none
int settings_side_fire(void);              // A on one of them this frame (1 or 2, once), else 0
bool settings_in_page(void);               // the cursor is in a page's rows (the bottom buttons take no ImGui focus else)
void settings_tabs_done(void);              // after the window's own B / Esc handling, each frame
const char *settings_present_name(const char *mode);   // the menu's name of a PW_VK_PRESENT mode; NULL for another

// Plugin API 6 (plugin/plugin_overlay.cpp): the core tabs (TAB_SCREEN..TAB_HACKS, not the mods') replayed into a
// recorder (option_rows.h OptSink) instead of ImGui, the same code as the menu's pages. Present thread.
struct OptSink;
int settings_tab_count(void);
const char *settings_tab_name(int tab);              // localised; NULL for a bad tab
int settings_tab_record(int tab, OptSink *sink);     // 0 done, -1 a bad tab (or a pass is running)
void settings_confirm_reset(void);                   // the Advanced tab's confirmed reset of every setting
