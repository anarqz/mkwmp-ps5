// (Port World, from anarqz/mkw-recomp's core/hacks/lock.c at native-ui 1e8bfb49, MIT) The hacks' lock (plugin API 6,
// MkwPluginApi.hacks_lock): while a plugin says the player is online, the hacks that can be used to cheat are ignored
// whatever portworld.ini or the environment says, where each is read: turbo (turbo.c), freeze (freeze.c) and the input
// script's playback (input/input_script.c); the menu's Hacks tab greys their rows out with Same randomness
// (ui/menu/settings_tabs.cpp). The seed applies at start and cannot be taken back live: hacks_lock says when it is on.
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
    static _Atomic int last_stuck = -1;   // a plugin may call this every second: a line only when something changed
    int stuck_changed = atomic_exchange(&last_stuck, on ? stuck : -1) != (on ? stuck : -1);
    if ((on != 0) != (was != 0) || (on && stuck_changed))
        rt_log("hacks: %s by a plugin%s", on ? "locked" : "unlocked", stuck & MKW_HACK_SEED ? "; on since the start: seed" : "");
    return stuck;
}
