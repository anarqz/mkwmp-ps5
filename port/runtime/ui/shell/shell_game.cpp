// (Port World) The part of shell.h a game with no start screen needs (the console boots straight into the game): which
// UI the in-game menu shows, and the hand-offs the pages make to whichever host draws them, here always the in-game
// overlay (ui/overlay: shell_page_sink). anarqz/mkw-recomp has these in its start screen's files (shell_host.cpp,
// shell_view.cpp), which are not brought over.
#include <cstring>
#include <vector>

#include "shell.h"

extern "C" {
#include "cfg.h"
void rt_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
}

namespace {
ShellPageSink g_sink;   // the overlay's view sets it while it lives (present thread)
}

// PW_UI: native (the default) draws the native UI's overlay in the in-game menu's place; classic keeps PortWorld's own
// menu. Read once; a value that is neither warns and gives the default.
extern "C" int shell_native(void) {
    static int v = -1;
    if (v >= 0) return v;
    const char *s = cfg_get("PW_UI");
    v = 1;
    if (s && !strcmp(s, "classic")) v = 0;
    else if (s && *s && strcmp(s, "native")) rt_log("ui: PW_UI=%s is neither native nor classic: native", s);
    rt_log("ui: the in-game menu is the %s one", v ? "native UI's overlay" : "classic");
    return v;
}

extern "C" void shell_back_used(void) {
    if (g_sink.back_used) g_sink.back_used(g_sink.self);
}

extern "C" void shell_mods_changed(void) {
    if (g_sink.mods_changed) g_sink.mods_changed(g_sink.self);
}

void shell_hints(const std::vector<kit::Hint> &hints) {
    if (g_sink.hints) g_sink.hints(g_sink.self, hints);
}

void shell_page_sink(const ShellPageSink *sink) { g_sink = sink ? *sink : ShellPageSink(); }
