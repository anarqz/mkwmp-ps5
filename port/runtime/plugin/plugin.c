// Native plugins (mkw_plugin.h): shared libraries in mods/<mod>/plugin/ of the enabled mods, loaded at start before the
// game code, each handed the API table. The runtime knows nothing of what a plugin does: it gives generic hooks (an
// override by symbol or by guest address, the game-loaded callback, calls into guest code) and the plugin decides.
//
// (Port World) Built-in plugins: an outside project's plugin compiled into the executable (tools/build/build.py
// --plugin, builtin_plugins.c), for a system that loads no libraries (the PS5: plat_lib_open answers NULL there). It
// gets the same table and the same mod folder, mods/<mod>, as a library would.
#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>

#include <SDL3/SDL.h>

#include "cfg.h"
#include "dispatch.h"
#include "hacks.h"   // (Port World) hacks_lock
#include "host.h"
#include "mkw_plugin.h"
#include "mod_settings.h"
#include "players.h"
#include "plugin.h"
#include "ui_ext.h"
#include "ui_text.h"
#include "version.h"
#include "platform/platform.h"
#include "ui/menu/menu.h"

_Static_assert(offsetof(MkwCpu, x) == offsetof(Cpu, x), "MkwCpu.x");
_Static_assert(offsetof(MkwCpu, sp) == offsetof(Cpu, sp), "MkwCpu.sp");
_Static_assert(offsetof(MkwCpu, pc) == offsetof(Cpu, pc), "MkwCpu.pc");

#ifdef _WIN32
#define PLUGIN_EXT ".dll"
#else
#define PLUGIN_EXT ".so"
#endif

enum { MAX_PLUGINS = 32, MAX_LOADED_CB = 64 };

typedef struct {
    MkwPluginApi api;   // first: the table the plugin keeps
    char mod_dir[PLAT_PATH_MAX * 2], mod_name[64], file[256];
} Plugin;

static Plugin plugins[MAX_PLUGINS];
static int nplugins, in_init;
static struct { void (*cb)(void *); void *user; } loaded_cb[MAX_LOADED_CB], exit_cb[MAX_LOADED_CB];
static int nloaded_cb, nexit_cb, game_loaded;

static void api_log(const char *fmt, ...) {
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    rt_log("plugin: %s", line);
}

static int api_override_symbol(const char *name, MkwGuestFn fn) {
    if (!in_init || !name || !*name || !fn) {
        rt_log("plugin: override_symbol(%s) refused: only from mkw_plugin_init, with a name and a function", name ? name : "NULL");
        return 0;
    }
    char *copy = strdup(name);
    if (!copy) rt_fatal("plugin: out of memory");
    hostfn_add_override(copy, (GuestFn)fn);
    return 1;
}

static MkwGuestFn api_stock(const char *name) { return name ? (MkwGuestFn)hostfn_stock(name) : NULL; }

static void api_on_game_loaded(void (*cb)(void *user), void *user) {
    if (!in_init || !cb || nloaded_cb == MAX_LOADED_CB) {
        rt_log("plugin: on_game_loaded refused: only from mkw_plugin_init, at most %d callbacks", MAX_LOADED_CB);
        return;
    }
    loaded_cb[nloaded_cb].cb = cb;
    loaded_cb[nloaded_cb++].user = user;
}

static int api_override_address(uint64_t addr, MkwGuestFn fn) {
    if ((!in_init && !game_loaded) || !rt_dispatch_override(addr, (GuestFn)fn)) {
        rt_log("plugin: override_address(%#llx) refused: only from mkw_plugin_init or on_game_loaded, at a function "
               "start", (unsigned long long)addr);
        return 0;
    }
    return 1;
}

static int api_guest_modules(void) { return ldr_count(); }

static uint64_t api_guest_symbol(const char *name) { return ldr_count() && name ? ldr_symbol(name) : 0; }

static uint64_t api_module_base(const char *name) {
    for (int i = 0; name && i < ldr_count(); i++)
        if (!strcmp(ldr_module(i)->name, name)) return ldr_module(i)->base;
    return 0;
}

static uint64_t api_call(MkwCpu *c, uint64_t fn, int n, ...) {
    uint64_t a[8] = {0};
    if (n < 0 || n > 8) rt_fatal("plugin: call with %d arguments (at most 8)", n);
    va_list ap;
    va_start(ap, n);
    for (int i = 0; i < n; i++) a[i] = va_arg(ap, uint64_t);
    va_end(ap);
    return rt_call((Cpu *)c, fn, n, a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]);
}

// A symbol override sits at its host slot (pc in the host-function window): the loader kept the game's definition as
// the slot's original. An address override sits at the game's address: dispatch.c kept the translated function.
static uint64_t api_call_original(MkwCpu *m) {
    Cpu *c = (Cpu *)m;
    if (c->pc >= RT_HOSTFN_BASE && c->pc < RT_RET_HOST) return rt_original(c);
    GuestFn f = rt_dispatch_original(c->pc);
    if (!f) rt_fatal("plugin: call_original at %#llx: not inside an override", (unsigned long long)c->pc);
    uint64_t pc = c->pc;
    f(c);   // translated code returns to its C caller at the guest's RET
    c->pc = pc;
    return c->x[0];
}

static MkwCpu *api_current_cpu(void) { return (MkwCpu *)kern_cpu(); }

static int api_overlay_set(MkwOverlayFn draw, void *user) {
    if (!in_init || !plugin_overlay_add(draw, user)) {
        rt_log("plugin: overlay_set refused: only from mkw_plugin_init, with a function, at most 16");
        return 0;
    }
    return 1;
}

// ---- (Port World) version 2, as anarqz/mkw-recomp's plugin.c (native-ui, 1e8bfb49)
static int api_on_exit(void (*cb)(void *user), void *user) {
    if (!in_init || !cb || nexit_cb == MAX_LOADED_CB) {
        rt_log("plugin: on_exit refused: only from mkw_plugin_init, at most %d callbacks", MAX_LOADED_CB);
        return 0;
    }
    exit_cb[nexit_cb].cb = cb;
    exit_cb[nexit_cb++].user = user;
    return 1;
}

static char profile_name[PLAYER_NAME_BYTES];   // the player playing (player_name of rt_config()->profile)

// The table has no context argument, so each plugin slot gets its own pair of entries that know whose settings they
// are: the player playing (rt_config()->profile) and the slot's mod.
static int setting_get_of(int i, const char *key, char *out, size_t cap) {
    return mod_settings_get(rt_config()->profile, plugins[i].mod_name, key, out, cap);
}
static int setting_set_of(int i, const char *key, const char *value) {
    return mod_settings_set(rt_config()->profile, plugins[i].mod_name, key, value);
}
#define SLOT(i)                                                                                                   \
    static int sget##i(const char *k, char *o, size_t n) { return setting_get_of(i, k, o, n); }                   \
    static int sset##i(const char *k, const char *v) { return setting_set_of(i, k, v); }
SLOT(0) SLOT(1) SLOT(2) SLOT(3) SLOT(4) SLOT(5) SLOT(6) SLOT(7) SLOT(8) SLOT(9) SLOT(10) SLOT(11) SLOT(12) SLOT(13)
SLOT(14) SLOT(15) SLOT(16) SLOT(17) SLOT(18) SLOT(19) SLOT(20) SLOT(21) SLOT(22) SLOT(23) SLOT(24) SLOT(25) SLOT(26)
SLOT(27) SLOT(28) SLOT(29) SLOT(30) SLOT(31)
#undef SLOT
#define S(i) sget##i
static int (*const setting_get_slot[MAX_PLUGINS])(const char *, char *, size_t) = {
    S(0), S(1), S(2), S(3), S(4), S(5), S(6), S(7), S(8), S(9), S(10), S(11), S(12), S(13), S(14), S(15),
    S(16), S(17), S(18), S(19), S(20), S(21), S(22), S(23), S(24), S(25), S(26), S(27), S(28), S(29), S(30), S(31)};
#undef S
#define S(i) sset##i
static int (*const setting_set_slot[MAX_PLUGINS])(const char *, const char *) = {
    S(0), S(1), S(2), S(3), S(4), S(5), S(6), S(7), S(8), S(9), S(10), S(11), S(12), S(13), S(14), S(15),
    S(16), S(17), S(18), S(19), S(20), S(21), S(22), S(23), S(24), S(25), S(26), S(27), S(28), S(29), S(30), S(31)};
#undef S
_Static_assert(MAX_PLUGINS == 32, "one setting slot per plugin");

// Named extensions: "ui" is ui_ext.c's (mkw_ui.h), as anarqz/mkw-recomp's plugin.c. One entry per plugin slot, as
// setting_get: the table has no context argument (the extension's own table has one).
static const void *extension_of(int i, const char *name, uint32_t version) {
    return ui_ext_api(plugins[i].mod_name, plugins[i].mod_dir, plugins[i].file, name, version);
}
#define SLOT(i) static const void *ext##i(const char *n, uint32_t v) { return extension_of(i, n, v); }
SLOT(0) SLOT(1) SLOT(2) SLOT(3) SLOT(4) SLOT(5) SLOT(6) SLOT(7) SLOT(8) SLOT(9) SLOT(10) SLOT(11) SLOT(12) SLOT(13)
SLOT(14) SLOT(15) SLOT(16) SLOT(17) SLOT(18) SLOT(19) SLOT(20) SLOT(21) SLOT(22) SLOT(23) SLOT(24) SLOT(25) SLOT(26)
SLOT(27) SLOT(28) SLOT(29) SLOT(30) SLOT(31)
#undef SLOT
#define S(i) ext##i
static const void *(*const extension_slot[MAX_PLUGINS])(const char *, uint32_t) = {
    S(0), S(1), S(2), S(3), S(4), S(5), S(6), S(7), S(8), S(9), S(10), S(11), S(12), S(13), S(14), S(15),
    S(16), S(17), S(18), S(19), S(20), S(21), S(22), S(23), S(24), S(25), S(26), S(27), S(28), S(29), S(30), S(31)};
#undef S

// (Kart World, mkw-recomp #1050) Version 7: the game's clock (game.c, 60 Hz ticks counted at presents) and the host's
// monotonic one (not the guest's, which the turbo speeds up), for a plugin that measures game time against real time.
// Each read is atomic on its own; a present between the two moves the ticks by one frame.
static void api_game_clock(uint64_t *game_ticks, uint64_t *mono_ns) {
    if (game_ticks) *game_ticks = frame_step_ticks();
    if (mono_ns) *mono_ns = kern_now_ns();
}

static const MkwPluginApi api_template = {
    .size = sizeof(MkwPluginApi),
    .version = PW_PLUGIN_API_VERSION,
    .log = api_log,
    .cfg_get = cfg_get,
    .guest_modules = api_guest_modules,
    .guest_symbol = api_guest_symbol,
    .module_base = api_module_base,
    .override_symbol = api_override_symbol,
    .stock = api_stock,
    .on_game_loaded = api_on_game_loaded,
    .override_address = api_override_address,
    .call = api_call,
    .call_original = api_call_original,
    .current_cpu = api_current_cpu,
    .core_away = kern_core_away,
    .core_back = kern_core_back,
    .notice = menu_notice,
    .overlay_set = api_overlay_set,
    .overlay_show = plugin_overlay_show,
    .on_exit = api_on_exit,
    .hacks_lock = hacks_lock,   // (Port World) version 6's: core/hacks/lock.c
    .game_clock = api_game_clock,   // (Kart World) version 7's
    // language, profile_name, setting_get, setting_set and extension: per plugin (start_plugin)
};

// A plugin that declines or fails to load is told to the player too: the mod they enabled does nothing this run.
static void plugin_problem(const Plugin *p, const char *what) {
    rt_log("plugin: %s/plugin/%s: %s", p->mod_name, p->file, what);
    char msg[512];
    snprintf(msg, sizeof msg, "The mod \"%s\" did not start (%s): %s.\nThe game goes on without it.", p->mod_name,
             p->file, what);
    SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_WARNING, "Port World", msg, NULL);
}

// The table filled for slot nplugins (q, its mod_name, mod_dir and file set) and init called; 1 when it stayed loaded.
static int start_plugin(Plugin *q, MkwPluginInit init) {
    q->api = api_template;
    q->api.port_version = rt_port_version;
    q->api.game_version = rt_version()->display;
    q->api.game_id = RT_GAME_ID;
    q->api.mod_dir = q->mod_dir;
    q->api.mod_name = q->mod_name;
    q->api.language = menu_lang();
    if (!profile_name[0]) player_name(rt_config()->profile, profile_name);
    q->api.profile_name = profile_name;
    q->api.setting_get = setting_get_slot[nplugins];
    q->api.setting_set = setting_set_slot[nplugins];
    q->api.extension = extension_slot[nplugins];
    const char *message = NULL;
    in_init = 1;
    int r = init(&q->api, PW_PLUGIN_API_VERSION, &message);
    in_init = 0;
    if (r) {
        char why[300];
        snprintf(why, sizeof why, "%s (code %d)", message && *message ? message : "it declined to start", r);
        plugin_problem(q, why);
        ui_ext_drop(q->mod_name, q->file);   // what it registered through extension("ui") goes
        return 0;   // its overrides stay: a plugin declines before it installs any
    }
    rt_log("plugin: %s/plugin/%s loaded (API %d)", q->mod_name, q->file, PW_PLUGIN_API_VERSION);
    nplugins++;
    return 1;
}

static int load_one(const char *name, void *ctx) {
    Plugin *p = ctx;
    if (nplugins == MAX_PLUGINS) {
        rt_log("plugin: more than %d plugins: %s/plugin/%s not loaded", MAX_PLUGINS, p->mod_name, name);
        return 0;
    }
    Plugin *q = &plugins[nplugins];
    *q = *p;
    snprintf(q->file, sizeof q->file, "%s", name);
    char path[sizeof q->mod_dir + 300];
    snprintf(path, sizeof path, "%s/plugin/%s", q->mod_dir, name);
    void *lib = plat_lib_open(path);
    MkwPluginInit init = lib ? (MkwPluginInit)plat_lib_sym(lib, "mkw_plugin_init") : NULL;
    if (!init) {
        plugin_problem(q, lib ? "it has no mkw_plugin_init" : "the library does not load");
        return 1;
    }
    if (start_plugin(q, init)) ui_ext_game_init(lib, q->mod_name, q->mod_dir, q->file);   // its mkw_ui_init, if any
    return 1;
}

// (Port World) mod is a built-in plugin's name: started as a library of mods/<mod>/plugin would be, its folder made if
// missing (its own files go there: a log, its settings' defaults). 1 when it was one.
static int load_builtin(const Plugin *p) {
    for (const PwBuiltinPlugin *b = pw_builtin_plugins; b->name; b++) {
        if (strcmp(b->name, p->mod_name)) continue;
        if (nplugins == MAX_PLUGINS) {
            rt_log("plugin: more than %d plugins: the built-in %s not started", MAX_PLUGINS, b->name);
            return 1;
        }
        Plugin *q = &plugins[nplugins];
        *q = *p;
        snprintf(q->file, sizeof q->file, "(built in)");
        plat_file_mkdir_p(q->mod_dir);
        if (start_plugin(q, b->init)) ui_ext_game_init_fn(b->ui_init, q->mod_name, q->mod_dir, q->file);
        return 1;
    }
    return 0;
}

// (Port World) Every built-in plugin starts, first and always, whatever PW_MODS says: it is built into this executable
// because whoever built it wanted it there (MKWMP's online play), and PW_MODS is the player's list of the mods they
// installed (a romfs mod set by hand must not turn online play off). PW_MODS then names the other mods; a built-in
// one it names is not started twice.
void plugins_load(void) {
    ui_ext_game_start(rt_config()->profile);   // the "ui" extension's host: the game (the player's folder for the mods)
    for (const PwBuiltinPlugin *b = pw_builtin_plugins; b->name; b++) {
        Plugin p = {0};
        snprintf(p.mod_name, sizeof p.mod_name, "%s", b->name);
        snprintf(p.mod_dir, sizeof p.mod_dir, "%s/mods/%s", cfg_game_dir(), b->name);
        load_builtin(&p);
    }
    const char *list = cfg_get("PW_MODS");
    if (!list || !*list) return;
    // by hand, not strtok: its state is the C library's, which a plugin's init may use too
    for (const char *s = list; *s;) {
        const char *end = strchr(s, ','), *next = end ? end + 1 : s + strlen(s);
        if (!end) end = next;
        while (s < end && (*s == ' ' || *s == '\t')) s++;
        while (end > s && (end[-1] == ' ' || end[-1] == '\t')) end--;
        char t[64];
        size_t n = (size_t)(end - s);
        int fits = n && n < sizeof t;
        if (fits) memcpy(t, s, n), t[n] = 0;
        s = next;
        if (!fits) continue;
        Plugin p = {0};
        snprintf(p.mod_name, sizeof p.mod_name, "%s", t);
        snprintf(p.mod_dir, sizeof p.mod_dir, "%s/mods/%s", cfg_game_dir(), t);
        int seen = 0;   // a mod listed twice (PW_MODS set by hand), or a built-in one (started above), starts once
        for (int i = 0; i < nplugins; i++) seen |= !strcmp(plugins[i].mod_name, t);
        int builtin = 0;
        for (const PwBuiltinPlugin *b = pw_builtin_plugins; b->name; b++) builtin |= !strcmp(b->name, t);
        if (seen || builtin) {
            if (!builtin) rt_log("plugin: %s is listed twice in PW_MODS: started once", t);
            continue;   // (Port World) a built-in plugin that failed to start is not looked for as a library either
        }
        char dir[sizeof p.mod_dir + 16];
        snprintf(dir, sizeof dir, "%s/plugin", p.mod_dir);
        if (plat_dir_exists(dir)) plat_file_list(dir, PLUGIN_EXT, load_one, &p);
    }
}

void plugins_game_loaded(void) {
    game_loaded = 1;
    for (int i = 0; i < nloaded_cb; i++) loaded_cb[i].cb(loaded_cb[i].user);
}

void plugins_started(void) { game_loaded = 0; }

// (Port World) the mods' tabs of the in-game menu's settings (MkwPluginApi.settings_tab, drawn with Dear ImGui by
// anarqz/mkw-recomp's mod_page_ui.cpp): none here, this runtime does not take settings_tab (a mod's pages come through
// the "ui" extension instead). For the native UI's Settings page (ui/pages/settings.cpp).
int plugins_tab_count(void) { return 0; }
const char *plugins_tab_title(int i) { return (void)i, NULL; }
void plugins_tab_draw(int i, float scale) { (void)i, (void)scale; }
void plugins_tab_shown(int i) { (void)i; }

// (Port World) the plugins that started, for the native overlay's Mods tab (ui/overlay/overlay_host.cpp)
int plugins_count(void) { return nplugins; }
const char *plugins_mod_name(int i) { return i >= 0 && i < nplugins ? plugins[i].mod_name : ""; }

// (Port World) the plugins' on_exit callbacks, once: the window closing and the game's own exit may both get here.
void plugins_exit(void) {
    static volatile int32_t done;
    if (plat_xchg32(&done, 1)) return;
    if (nexit_cb) rt_log("plugin: game ending: %d exit callback(s)", nexit_cb);
    for (int i = 0; i < nexit_cb; i++) exit_cb[i].cb(exit_cb[i].user);
    ui_ext_host_end();   // the "ui" extension's on_close callbacks
}
