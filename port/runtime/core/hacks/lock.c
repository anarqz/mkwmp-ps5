// (Port World, from anarqz/mkw-recomp's core/hacks/lock.c at native-ui 1e8bfb49, MIT) The hacks' lock (plugin API 6,
// MkwPluginApi.hacks_lock): while a plugin says the player is online, the hacks that can be used to cheat are ignored
// whatever portworld.ini or the environment says, where each is read: turbo (turbo.c), freeze (freeze.c) and the input
// script's playback (input/input_script.c); the menu's Hacks tab greys their rows out with Same randomness
// (ui/menu/settings_tabs.cpp). (Kart World, mkw-recomp 579ce8e4) The frame rate is automatic too (core/boot/game.c
// fps_setting; the Screen tab greys Frame rate out): a fixed rate the console does not hold runs the race slower than
// real time, so that player falls behind. The seed applies at start and cannot be taken back live: hacks_lock says when it is on.
// (PortWorld has no logic rate setting: MKW_HACK_LOGIC_HZ is never returned.) The other hacks (Classic GP / VS,
// unlock everything, the quick race, skip movies) are left as they are.
#include <stdatomic.h>

#include "cfg.h"
#include "hacks.h"
#include "host.h"
#include "mkw_plugin.h"

static _Atomic int locked;

int hacks_locked(void) { return atomic_load_explicit(&locked, memory_order_relaxed); }

int hacks_lock(int on) {
    int was = atomic_exchange(&locked, on != 0);   // a frozen game runs again at its next present (freeze.c)
    int stuck = 0;
    if (on && (seed_used() || *cfg_value("PW_SEED"))) stuck |= MKW_HACK_SEED;   // the generators seeded at start
    // (Kart World, mkw-recomp #1050, API 7) mods' exefs/ code changes built into the game's code: no lock takes them
    // out, and a patch that changes the game's pacing (a 30 FPS one) changes its speed
    if (on && rt_game_code_mods() > 0) stuck |= MKW_HACK_CODE_MODS;
    static _Atomic int last_stuck = -1;   // a plugin may call this every second: a line only when something changed
    int stuck_changed = atomic_exchange(&last_stuck, on ? stuck : -1) != (on ? stuck : -1);
    if ((on != 0) != (was != 0) || (on && stuck_changed))
        rt_log("hacks: %s by a plugin%s%s%s", on ? "locked" : "unlocked", stuck ? "; on since the start:" : "",
               stuck & MKW_HACK_SEED ? " seed" : "", stuck & MKW_HACK_CODE_MODS ? " code mods" : "");
    return stuck;
}
