// (ps5) PS5 implementation of platform.h, process, time, language, libraries and machine load (the parts: ps5_int.h).
// Only what the title links (ps5/toolchain/link_title.sh lists it): the desktop parts of linux_sys.c (shortcuts, URL
// schemes, the clipboard, xdg-open, /proc and sysfs) have nothing to stand on here and are not built. A title is one
// static executable with no other process, so the IPC (Discord) has no peer and libraries cannot be loaded.
// SPDX-License-Identifier: GPL-3.0-or-later
#include <sys/types.h>
#include <sys/stat.h>
#include <errno.h>
#include <pthread.h>
#include <pthread_np.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <ps5platform/heap.h>
#include <ps5platform/memory.h>
#include <ps5platform/shm.h>

#include "platform.h"
#include "ps5_int.h"

extern char __ehdr_start[];   // the executable's first byte (lld)

static uint64_t start_ns;
__attribute__((constructor)) static void note_start(void) { start_ns = plat_now_ns(); }

// ---- start and end of the title
int sceSystemServiceHideSplashScreen(void);
int sceSystemServiceLoadExec(const char *path, const char *const *argv);
int ps5_klog_capture_stderr(const char *prefix);   // ps5platform/klog.h
int sceKernelUsleep(unsigned microseconds);

// The title ends by asking the shell to close it: exit() and _exit() kill it, and the console then reports a crash
// over a run that worked. The shell closes the title asynchronously, so this waits and never returns.
static _Noreturn void title_exit(int status) {
    rt_logf("ps5: exit status %d: asking the shell to close the title\n", status);
    fflush(NULL);
    void rt_log_drain(void);   // core/boot/main.c: the queued lines, written on this thread
    rt_log_drain();
    ps5_log_sync();   // the log's last lines on the drive before the shell closes the title
    sceSystemServiceLoadExec("exit", NULL);
    for (;;) sceKernelUsleep(100000);
}

void catchReturnFromMain(int status) { title_exit(status); }   // the title's CRT calls it after main returns

void plat_exit(int code) { title_exit(code); }

// (MKWMP) The MKWMP package (ps5/package/make_ffpkg.sh): an image without the game, whose read-only files are put
// into the writable data folder where the runtime reads them (pipeline-pairs.bin beside pipeline-keys.bin, the mod's
// files in mods/<mod>/), each copied when missing or of another size: a new package brings its own.
static int seed_file(const char *src, const char *dst) {
    struct stat s, d;
    if (stat(src, &s) || !S_ISREG(s.st_mode)) return 0;
    if (!stat(dst, &d) && d.st_size == s.st_size) return 0;
    FILE *in = fopen(src, "rb"), *out = in ? fopen(dst, "wb") : NULL;
    char b[65536];
    size_t n;
    int ok = in && out;
    while (ok && (n = fread(b, 1, sizeof b, in)) > 0) ok = fwrite(b, 1, n, out) == n;
    if (out) ok = !fclose(out) && ok;
    if (in) fclose(in);
    if (!ok) unlink(dst);
    return ok;
}

#include <dirent.h>
static int seed_tree(const char *src, const char *dst) {   // files copied, folders made as needed
    DIR *dir = opendir(src);
    if (!dir) return 0;
    mkdir(dst, 0755);
    int n = 0;
    for (struct dirent *e; (e = readdir(dir));) {
        if (e->d_name[0] == '.') continue;
        char s[512], d[512];
        snprintf(s, sizeof s, "%s/%s", src, e->d_name);
        snprintf(d, sizeof d, "%s/%s", dst, e->d_name);
        struct stat st;
        if (stat(s, &st)) continue;
        n += S_ISDIR(st.st_mode) ? seed_tree(s, d) : seed_file(s, d);
    }
    closedir(dir);
    return n;
}

// The game's .nup beside the data (the package does not carry it): the one there, whatever its name.
static int nup_found(const char *name, void *ctx) {
    char *out = ctx;
    if (!out[0]) snprintf(out, 512, "%s", name);
    return 0;
}

// (MKWMP) The data folder was called mkwps5, and its settings file portworld.ini, before the MKWMP rename: a folder
// of that name with no mkwmp beside it is renamed in place (same drive: the .nup, saves and caches move with it),
// once, and its portworld.ini with it.
static void migrate_data_folder(void) {
    static const char *const parents[] = {"/mnt/usb0", "/mnt/usb1", "/mnt/usb2", "/mnt/usb3", "/mnt/usb4", "/mnt/usb5",
                                          "/mnt/usb6", "/mnt/usb7", "/mnt/ext0", "/mnt/ext1",
                                          "/mnt/ext0/homebrew/PPSA99180", "/mnt/ext1/homebrew/PPSA99180",
                                          "/data/homebrew/PPSA99180"};
    for (size_t i = 0; i < sizeof parents / sizeof parents[0]; i++) {
        char old_dir[96], new_dir[96], old_ini[128], new_ini[128];
        snprintf(old_dir, sizeof old_dir, "%s/mkwps5", parents[i]);
        snprintf(new_dir, sizeof new_dir, "%s/mkwmp", parents[i]);
        if (plat_dir_exists(old_dir) && !plat_dir_exists(new_dir)) {
            int r = rename(old_dir, new_dir) ? errno : 0;
            rt_logf("ps5: data folder %s renamed to %s: %s\n", old_dir, new_dir, r ? strerror(r) : "done");
        }
        snprintf(old_ini, sizeof old_ini, "%s/portworld.ini", new_dir);
        snprintf(new_ini, sizeof new_ini, "%s/mkwmp.ini", new_dir);
        if (plat_file_exists(old_ini) && !plat_file_exists(new_ini)) {
            int r = rename(old_ini, new_ini) ? errno : 0;
            rt_logf("ps5: %s renamed to mkwmp.ini: %s\n", old_ini, r ? strerror(r) : "done");
        }
    }
}

// The title's data folder on a USB drive, never the console's internal SSD (CLAUDE.md, docs/PHASE4_DESIGN.md §4):
// MKWMP_PS5_ROOT, else the first of /mnt/usb<N>/mkwmp (N 0-7), /mnt/ext<N>/mkwmp (N 0-1), /app0/mkwmp that exists
// (/app0 only counts when the title folder itself sits on an external drive, as docs/PHASE5_TEST.md installs it). It becomes the game folder (MKWMP_GAME_DIR:
// exefs/, romfs/ or the .nup that mkwmp.ini names, profile/, logs/, mkwmp.ini, the pipeline cache and spirv/) and the working
// directory, so the diagnostics' relative paths (build/, dump/) land on the drive too. Without one the title closes
// having written nothing. Called first in main (core/boot/main.c), before any setting is read.
void ps5_boot(void) {
    // RADV fills every unbound sparse range with zeros unless told otherwise (ps5/patches): leaving the large ones
    // unbacked faulted the GPU (console run 36, 2026-11-18: GPU_FAULT_PAGE_FAULT_ASYNC in ShadowMountPlus's log)
    if (!getenv("RADV_PS5_SPARSE_ZEROFILL")) setenv("RADV_PS5_SPARSE_ZEROFILL", "1", 0);
    ps5_klog_capture_stderr("[mkw] ");   // standard error to the console's kernel log, readable over the network
    rt_logf("ps5: splash dismissed: %d\n", sceSystemServiceHideSplashScreen());
    migrate_data_folder();
    static char root[64];
    const char *e = getenv("MKWMP_PS5_ROOT");
    if (e && *e) snprintf(root, sizeof root, "%s", e);
    // USB drives, then the console's extended storage (exFAT/BFS drives at /mnt/ext<N>), then the title's own folder
    // (/app0) when ShadowMountPlus runs it from such a drive: a sandboxed title may not see /mnt at all.
    for (int n = 0; n < 11 && !root[0]; n++) {
        char probe[64];
        if (n < 8) snprintf(probe, sizeof probe, "/mnt/usb%d/mkwmp", n);
        else if (n < 10) snprintf(probe, sizeof probe, "/mnt/ext%d/mkwmp", n - 8);
        else snprintf(probe, sizeof probe, "/app0/mkwmp");
        // the title folder by its real path before /app0: /app0 (the sandbox's mount of it) refuses chdir and mkdir of an
        // existing directory (console runs 1-7, 2026-11-18), the drive's own path is the same files without that mount
        // (MKWMP) and the console's own /data/homebrew, where the owner's titles live (ShadowMountPlus scans it):
        // the data of a folder install there carries on under the MKWMP package
        if (n == 10)
            for (int x = 0; x < 3 && !root[0]; x++) {
                char real[64];
                if (x < 2) snprintf(real, sizeof real, "/mnt/ext%d/homebrew/PPSA99180/mkwmp", x);
                else snprintf(real, sizeof real, "/data/homebrew/PPSA99180/mkwmp");
                if (plat_dir_exists(real)) snprintf(root, sizeof root, "%s", real);
            }
        if (root[0]) break;
        if (plat_dir_exists(probe)) snprintf(root, sizeof root, "%s", probe);
    }
    // (MKWMP, 30/11) the all-in-one .ffpkg brings the game and its data inside the image (/app0, read-only):
    // nothing to copy by hand, so the writable data folder (saves, logs, caches) may not exist yet. Make it beside
    // the titles on the extended storage, else on the first USB drive.
    // (MKWMP) the MKWMP package carries no game.nup: its exefs/ says it is a package as well
    int package = plat_file_exists("/app0/game.nup") || plat_file_exists("/app0/exefs/main.npdm");
    if (!root[0] && package) {
        static const char *const homes[] = {"/mnt/ext1/homebrew", "/mnt/ext0/homebrew", "/data/homebrew", "/mnt/usb0"};
        for (int i = 0; i < 4 && !root[0]; i++) {
            if (!plat_dir_exists(homes[i])) continue;
            char t[64];
            snprintf(t, sizeof t, i < 3 ? "%s/PPSA99180" : "%s", homes[i]);
            mkdir(t, 0755);
            snprintf(t + strlen(t), sizeof t - strlen(t), "/mkwmp");
            mkdir(t, 0755);
            if (plat_dir_exists(t)) snprintf(root, sizeof root, "%s", t);
        }
        if (root[0]) rt_logf("ps5: data folder made for the all-in-one package: %s\n", root);
    }
    if (!root[0] || !plat_dir_exists(root)) {
        rt_logf("ps5: FATAL: no data folder: make a folder mkwmp on a USB or extended-storage drive "
                        "or in the title folder (or set MKWMP_PS5_ROOT); nothing is written to the console\n");
        title_exit(71);
    }
    setenv("MKWMP_PS5_ROOT", root, 1);
    if (!getenv("MKWMP_GAME_DIR")) setenv("MKWMP_GAME_DIR", root, 1);
    {   // (MKWMP, 30/11) what the all-in-one .ffpkg brings in the image is used from there: the game, its code and
        // its translated shaders. An image without them (the title folder of the tests) changes nothing. The settings
        // stay in the data folder (the menu writes them): the image's copy only seeds a missing one.
        static const struct { const char *var, *path, *probe; } img[] = {
            {"MKWMP_ROMFS", "/app0/game.nup", "/app0/game.nup"},
            {"MKWMP_EXEFS", "/app0/exefs", "/app0/exefs/main.npdm"},
            {"MKWMP_SPIRV", "/app0/spirv", NULL},   // loose files (or shaders.pack): the folder itself
        };
        for (size_t i = 0; i < sizeof img / sizeof img[0]; i++)
            if (!getenv(img[i].var) && (img[i].probe ? plat_file_exists(img[i].probe) : plat_dir_exists(img[i].path))) {
                setenv(img[i].var, img[i].path, 1);
                rt_logf("ps5: %s from the package: %s\n", img[i].var, img[i].path);
            }
        char ini[96];
        snprintf(ini, sizeof ini, "%s/mkwmp.ini", root);
        FILE *src = plat_file_exists(ini) ? NULL : fopen("/app0/mkwmp.ini", "rb");
        if (src) {
            FILE *dst = fopen(ini, "wb");
            char b[4096];
            size_t n;
            while (dst && (n = fread(b, 1, sizeof b, src)) > 0) fwrite(b, 1, n, dst);
            if (dst) fclose(dst);
            fclose(src);
            rt_logf("ps5: mkwmp.ini seeded from the package: %s\n", dst ? "done" : "failed");
        }
        if (package && !plat_file_exists("/app0/game.nup")) {
            // (MKWMP) the MKWMP package: the game's .nup the player put in the data folder, whatever its name
            // (it overrides mkwmp.ini's romfs), and the image's files read from the data folder
            static char nup[512];
            plat_file_list(root, ".nup", nup_found, nup);
            if (nup[0] && !getenv("MKWMP_ROMFS")) {
                static char path[640];
                snprintf(path, sizeof path, "%s/%s", root, nup);
                setenv("MKWMP_ROMFS", path, 1);
                rt_logf("ps5: MKWMP_ROMFS from the data folder: %s\n", path);
            } else if (!nup[0]) {
                rt_logf("ps5: no .nup in %s: put the game's .nup there (the MKWMP package does not carry it)\n", root);
            }
            char d[128];
            snprintf(d, sizeof d, "%s/pipeline-pairs.bin", root);
            int pairs = seed_file("/app0/pipeline-pairs.bin", d);
            snprintf(d, sizeof d, "%s/mods", root);
            int mods = seed_tree("/app0/mods", d);
            if (pairs || mods) rt_logf("ps5: from the package into %s: pipeline-pairs.bin %s, %d mod files\n", root,
                                       pairs ? "copied" : "kept", mods);
        }
    }
    // the players' saves: profile/ beside the game data, never the build-time path baked into defaults.c (the fourth
    // console run ended on "account: cannot create /work/port/build/profile", the container's path)
    char prof[96];
    snprintf(prof, sizeof prof, "%s/profile", root);
    mkdir(prof, 0755);
    if (!getenv("MKWMP_PROFILE_DIR")) setenv("MKWMP_PROFILE_DIR", prof, 1);
    {   // what the sandbox answers, for the log (eighth console run: mkdir of an existing profile/ gave EPERM)
        char probe[112];
        struct stat st;
        snprintf(probe, sizeof probe, "%s/.probe-dir", root);
        int mk_new = mkdir(probe, 0755) ? errno : 0, mk_old = mkdir(prof, 0755) ? errno : 0;
        int ls = lstat(prof, &st) ? errno : 0, sd = stat(prof, &st) ? errno : (S_ISDIR(st.st_mode) ? 0 : -1);
        int rm = rmdir(probe) ? errno : 0;
        rt_logf("ps5: fs probe: mkdir new %d, mkdir existing %d, lstat %d, stat %d (0 a directory), rmdir %d\n", mk_new,
                mk_old, ls, sd, rm);
    }
    char fonts[96];   // the Switch's shared fonts (sdk/ov/ov_system.c): beside the game data on the drive
    snprintf(fonts, sizeof fonts, "%s/shared-fonts", root);
    if (!getenv("MKWMP_SHARED_FONTS")) setenv("MKWMP_SHARED_FONTS", fonts, 1);
    if (chdir(root)) rt_logf("ps5: chdir %s failed (%d)\n", root, errno);
    rt_logf("ps5: data folder %s\n", root);
    ps5_log_start(root);   // heartbeat every second, the log fsynced every 200 ms, a UDP copy when log_udp names a Mac
    ps5_vrange_pregrow();
}

// libps5platform keeps each committed 64 KiB unit in a hash table of 24-byte entries that doubles (calloc) when 3/4
// full; in the game that growth failed at 49,152 units (3,072 MiB committed, console runs 16-18, 2026-11-18): ENOMEM
// with 6 GB of direct memory free and a 64 KiB allocate-and-map working. Growing it now, while the heap is young:
// commit MKWMP_PS5_PREGROW_MB (8192) in a scratch range, then give it all back; the table keeps its size.
void ps5_vrange_pregrow(void) {
    const char *e = getenv("MKWMP_PS5_PREGROW_MB");
    size_t mb = e ? (size_t)atol(e) : 0;   // off: the table was not the limit (console run 19)
    if (!mb) return;
    size_t n = mb << 20;
    uint64_t t0 = plat_now_ns();
    void *base = NULL;
    int r = ps5_vrange_reserve(n, NULL, 0x10000, &base), c = -1;
    if (r == 0) {
        c = ps5_vrange_commit(base, n, PS5_SHM_READ | PS5_SHM_WRITE);
        ps5_vrange_release(base, n);   // releases the committed units with it
    }
    rt_logf("ps5: vrange table pregrown with %zu MiB: reserve %#x, commit %#x, %.0f ms\n", mb, (unsigned)r, (unsigned)c,
            (double)(plat_now_ns() - t0) / 1e6);
}

int plat_setenv(const char *name, const char *value) {
    return (value && *value ? setenv(name, value, 1) : unsetenv(name)) == 0;
}

uint32_t plat_process_id(void) {
    static uint32_t cached;
    if (!cached) cached = (uint32_t)getpid();
    return cached;
}
int plat_process_alive(uint32_t pid) { return pid == plat_process_id(); }   // the title is the only process of ours
uint64_t plat_process_uptime_ns(void) { return plat_now_ns() - start_ns; }
uint32_t plat_thread_id(void) { return (uint32_t)pthread_getthreadid_np(); }

uint64_t plat_unix_time_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

void plat_local_time(struct tm *out) {
    time_t t = time(NULL);
    localtime_r(&t, out);
}

int plat_gmtime(int64_t unix_s, struct tm *out) {
    time_t t = (time_t)unix_s;
    return unix_s >= 0 && unix_s <= PLAT_TIME_MAX && gmtime_r(&t, out) != NULL;
}

// Probes that run the executable again (--probe-*) cannot on the console: a title starts no process.
int plat_run_self(const char *env_name, const char *env_value, char *out, size_t cap, uint32_t timeout_ms) {
    (void)env_name, (void)env_value, (void)timeout_ms;
    if (cap) *out = 0;
    return -1;
}

int plat_random(void *out, size_t n) {   // arc4random_buf: the SDK platform's (radv-link.sh binds it)
    arc4random_buf(out, n);
    return 1;
}

// ---- local IPC: no peer on the console (Discord's Rich Presence finds nobody listening)
struct PlatIpc { int unused; };
PlatIpc *plat_ipc_open(const char *name) { return (void)name, NULL; }
int plat_ipc_send(PlatIpc *c, const void *data, size_t n) { return (void)c, (void)data, (void)n, 0; }
long plat_ipc_recv(PlatIpc *c, void *buf, size_t cap) { return (void)c, (void)buf, (void)cap, -1; }
void plat_ipc_close(PlatIpc *c) { (void)c; }

// ---- the executable
int plat_exe_path(char *out, size_t cap) { return snprintf(out, cap, "/app0/eboot.bin") < (int)cap; }
uintptr_t plat_exe_base(void) { return (uintptr_t)__ehdr_start; }

// The executable's code: the mapping that holds this function, as the console reports it (the linker script defines
// no etext). Read once, outside any signal handler: plat_crash_hook and fault_install call it first.
int32_t sceKernelQueryMemoryProtection(void *address, void **start, void **end, uint32_t *protection);   // ps5/kernel.h
static uintptr_t code_lo, code_hi;

void ps5_exe_code(uintptr_t *lo, uintptr_t *hi) {   // ps5_int.h
    if (!__atomic_load_n(&code_hi, __ATOMIC_ACQUIRE)) {
        void *s = NULL, *e = NULL;
        uint32_t prot = 0;
        if (sceKernelQueryMemoryProtection((void *)(uintptr_t)ps5_exe_code, &s, &e, &prot) == 0 && e > s)
            code_lo = (uintptr_t)s, __atomic_store_n(&code_hi, (uintptr_t)e, __ATOMIC_RELEASE);
    }
    *lo = code_lo, *hi = __atomic_load_n(&code_hi, __ATOMIC_ACQUIRE);
}

int plat_module_of(uintptr_t addr, char *name, size_t cap, uintptr_t *base) {   // the title is one module
    uintptr_t lo, hi;
    ps5_exe_code(&lo, &hi);
    if (addr < lo || addr >= hi) return 0;
    snprintf(name, cap, "eboot.bin");
    *base = (uintptr_t)__ehdr_start;
    return 1;
}

int plat_stderr_path(char *out, size_t cap) {   // the log's file, when boot redirected stderr into one (MKWMP_PS5_LOG)
    const char *p = getenv("MKWMP_PS5_LOG");
    return p && *p && snprintf(out, cap, "%s", p) < (int)cap;
}

// ---- language: the console's system language (sceSystemServiceParamGetInt, SCE_SYSTEM_SERVICE_PARAM_ID_LANG = 1), as a
// BCP 47 tag for the menu (ui_text.c) and the game's language (ov_system.c); the maintainer (18/11/2026): the menu always in the
// console's language. The codes are the system's SceSystemParamLang order; an unknown one or a failed call gives "" (the
// menu's English and the game's default, as before).
int sceSystemServiceParamGetInt(int id, int *value);
static const char *console_lang(void) {
    static const char *tag;
    static const char *const tags[] = {
        "ja-JP", "en-US", "fr-FR", "es-ES", "de-DE", "it-IT", "nl-NL", "pt-PT", "ru-RU", "ko-KR", "zh-TW", "zh-CN",
        "fi-FI", "sv-SE", "da-DK", "nb-NO", "pl-PL", "pt-BR", "en-GB", "tr-TR", "es-MX", "ar-AE", "fr-CA", "cs-CZ",
        "hu-HU", "el-GR", "ro-RO", "th-TH", "vi-VN", "id-ID", "uk-UA"};
    if (!tag) {
        int v = -1, r = sceSystemServiceParamGetInt(1, &v);
        tag = r == 0 && v >= 0 && v < (int)(sizeof tags / sizeof *tags) ? tags[v] : "";
        rt_logf("ps5: system language %d (%#x): %s\n", v, (unsigned)r, *tag ? tag : "unknown, the defaults");
    }
    return tag;
}
const char *plat_ui_language(void) { return console_lang(); }
const char *plat_user_locale(void) { return console_lang(); }
// The menu's CJK and Thai glyphs (ui/menu/menu_look.cpp) from the console's own fonts in /preinst/common/font (the maintainer,
// 2026-11-19: the menu in the console's language, Chinese and Japanese included; with no font they showed as boxes).
// The large ones (Japanese 3 MB, Chinese 8.3 MB) only for the menu's own language, the memory being short; Korean and
// Thai (0.4 MB, 50 KB) always, for the language names in the language row. One DFHei font covers both Chinese scripts.
int plat_font_path(const char *lang, char *out, size_t cap) {
    static const struct { const char *lang, *file; int big; } fonts[] = {
        {"ja", "SSTJpPro-Regular.otf", 1}, {"zh-Hans", "DFHEI5-SONY.ttf", 1}, {"zh-Hant", "DFHEI5-SONY.ttf", 1},
        {"ko", "SCEPS4Yoongd-Medium.otf", 0}, {"th", "SSTThai-Roman.otf", 0},
    };
    const char *ui = plat_ui_language();
    for (size_t i = 0; i < sizeof fonts / sizeof *fonts; i++) {
        if (strcmp(lang, fonts[i].lang)) continue;
        if (fonts[i].big) {   // only the menu's own language: the menu's setting, else the console's (ja-JP, zh-CN, zh-TW)
            const char *cfg_get(const char *name);
            const char *ml = cfg_get("MKWMP_MENU_LANG");
            if (ml && *ml && strcmp(ml, "auto")) {
                if (strcmp(ml, lang) && !(!strcmp(lang, "zh-Hans") && !strcmp(ml, "zh-CN")) &&
                    !(!strcmp(lang, "zh-Hant") && !strcmp(ml, "zh-TW")))
                    return 0;
            } else {
                const char *want = !strcmp(lang, "ja") ? "ja" : !strcmp(lang, "zh-Hans") ? "zh-CN" : "zh-TW";
                if (!ui || strncmp(ui, want, strlen(want))) return 0;
            }
        }
        return snprintf(out, cap, "/preinst/common/font/%s", fonts[i].file) < (int)cap;
    }
    return 0;
}

// ---- libraries: a title links everything in
void *plat_lib_open(const char *name) { return (void)name, NULL; }
void *plat_lib_sym(void *lib, const char *name) { return (void)lib, (void)name, NULL; }

// ---- machine load: not read on the console yet (the overlay shows -1)
struct PlatLoad { int unused; };
PlatLoad *plat_load_open(const uint8_t *gpu_luid) {
    (void)gpu_luid;
    static PlatLoad one;
    return &one;
}
void plat_load_close(PlatLoad *l) { (void)l; }
void plat_cpu_load(PlatLoad *l, float *total_pct, float *proc_pct, float *temp_c) {
    (void)l;
    *total_pct = *proc_pct = *temp_c = -1;
}
void plat_gpu_load(PlatLoad *l, float *load_pct, float *vram_used_mb) {
    (void)l;
    *load_pct = *vram_used_mb = -1;
}
uint64_t plat_gpu_vram_mib(uint32_t vendor, uint32_t device, const uint8_t *luid) {   // unified memory: no carve-out
    return (void)vendor, (void)device, (void)luid, 0;
}

// Direct memory: the system's total and free (ps5_memory_query); ours, the platform heap's plus our committed ranges.
// P26 (MKWMP_PS5_STATS_S, default 30; 0 = every call, as before): libps5platform's heap and shared-memory statistics
// (ps5_heap_stats, ps5_shm_live) walk its lists: 22 ms at the start of a session, 65 ms (92 at most) at 30 minutes
// (p153), and the heartbeat (each second), the perf line (each 60 frames) and the overlay's sampler called them, besides
// the mem watch. Their figures only go in logs, so they are taken at most that often, by one caller at a time; the others
// get the last ones. ps5_shm_live_cached is the heartbeat's way to the same copy.
static struct ps5_heap_stats g_heap_c;
static struct ps5_shm_stats g_shm_c;
static uint64_t g_stats_ns, g_stats_took[3];   // when last taken; time taken last, total, longest
static int32_t g_stats_busy;
static void stats_refresh(void) {
    static int64_t every_ns = -1;
    if (every_ns < 0) {
        const char *cfg_get(const char *name);
        const char *e = cfg_get("MKWMP_PS5_STATS_S");
        every_ns = (int64_t)((e && *e ? atof(e) : 30.0) * 1e9);
        if (every_ns < 0) every_ns = 0;
    }
    // MKWMP_PS5_STATS_SYNC=ab (diagnosis): in the B blocks of MKWMP_AB, taken at every call as before
    static int sync_mode = -1;
    if (sync_mode < 0) {
        int rt_knob(const char *name, const char *def);
        sync_mode = rt_knob("PS5_STATS_SYNC", "0");
    }
    int rt_ab(void);
    int every_call = sync_mode == 2 ? rt_ab() : sync_mode;
    uint64_t now = plat_now_ns(), last = __atomic_load_n(&g_stats_ns, __ATOMIC_ACQUIRE);
    if (!every_call && last && now - last < (uint64_t)every_ns) return;
    if (__atomic_exchange_n(&g_stats_busy, 1, __ATOMIC_ACQUIRE)) return;   // another caller is taking them
    struct ps5_heap_stats h = {0};
    struct ps5_shm_stats s = {0};
    ps5_heap_stats(&h);
    ps5_shm_live(&s);
    g_heap_c = h, g_shm_c = s;
    uint64_t took = plat_now_ns() - now;
    g_stats_took[0] = took, g_stats_took[1] += took;
    if (took > g_stats_took[2]) g_stats_took[2] = took;
    __atomic_store_n(&g_stats_ns, plat_now_ns(), __ATOMIC_RELEASE);
    __atomic_store_n(&g_stats_busy, 0, __ATOMIC_RELEASE);
}

void ps5_shm_live_cached(struct ps5_shm_stats *out) {   // ps5_log.c heartbeat
    stats_refresh();
    *out = g_shm_c;
}

void ps5_heap_stats_cached(uint64_t *in_use_mib, uint64_t *mapped_mib, uint32_t *segs) {
    stats_refresh();
    if (in_use_mib) *in_use_mib = (uint64_t)(g_heap_c.in_use_bytes >> 20);
    if (mapped_mib) *mapped_mib = (uint64_t)(g_heap_c.mapped_bytes >> 20);
    if (segs) *segs = (uint32_t)g_heap_c.segments;
}

void plat_process_memory(uint64_t *resident, uint64_t *private_bytes) {
    stats_refresh();
    *resident = *private_bytes = (uint64_t)g_heap_c.mapped_bytes + g_shm_c.committed_bytes + g_shm_c.object_bytes;
}

// The time of each part (P25): the heap and shared memory statistics, then the system's query; logged every 64 calls
// with the free ranges the query counted (its cost may grow with them: the direct memory in pieces).
void plat_mem_info(float *used_mb, float *total_mb, float *proc_mb) {
    struct ps5_memory_stats m = {0};
    uint64_t res, priv;
    static uint64_t n, ns[2], mx[2];
    uint64_t t0 = plat_now_ns();
    plat_process_memory(&res, &priv);
    uint64_t t1 = plat_now_ns();
    int ok = ps5_memory_query(&m);
    uint64_t t2 = plat_now_ns(), d[2] = {t1 - t0, t2 - t1};
    for (int i = 0; i < 2; i++) { ns[i] += d[i]; if (d[i] > mx[i]) mx[i] = d[i]; }   // one caller at a time (mem watch)
    if (++n % 64 == 0) {
        rt_logf("ps5: plat_mem_info %llu calls: heap+shm stats avg %.2f ms max %.2f ms, system query avg %.2f ms max %.2f "
                "ms; now %u free ranges, largest %llu MiB; stats taken last in %.2f ms, longest %.2f ms (MKWMP_PS5_STATS_S)\n",
                (unsigned long long)n, ns[0] / 64 / 1e6, mx[0] / 1e6, ns[1] / 64 / 1e6, mx[1] / 1e6, m.free_ranges,
                (unsigned long long)(m.largest_bytes >> 20), g_stats_took[0] / 1e6, g_stats_took[2] / 1e6);
        ns[0] = ns[1] = mx[0] = mx[1] = 0;
    }
    *proc_mb = (float)res / 1048576.f;
    if (ok && m.total_bytes) {
        *total_mb = (float)m.total_bytes / 1048576.f;
        *used_mb = (float)(m.total_bytes - m.free_bytes) / 1048576.f;
    } else *used_mb = *total_mb = -1;
}

// ---- desktop: the menu's "Copy system info" and "Open log folder" have nothing to reach on the console
int plat_clipboard_set(const char *utf8) { return (void)utf8, 0; }
int plat_open_folder(const char *path) { return (void)path, 0; }

// (MKWMP) an address in the console's browser, through the system service's launcher (libSceSystemService, as
// PS4 homebrew calls it). Weak: with a payload SDK that has no stub the title still links, and the call answers 0 (the
// caller shows the address instead). A mod's sign-in on 127.0.0.1 (Nextendo's) then reaches the title itself.
// TODO(console): confirm it opens the browser, and that the title keeps running behind it.
// Strong: a weak reference does not keep libSceSystemService under --as-needed, and link_title.sh binds the rest to 0.
int sceSystemServiceLaunchWebBrowser(const char *uri, void *param);

int plat_open_url(const char *url) {
    if (!url || (strncmp(url, "http://", 7) && strncmp(url, "https://", 8))) return 0;
    int r = sceSystemServiceLaunchWebBrowser(url, NULL);
    if (r) rt_logf("ps5: the browser did not open (%#x)\n", (unsigned)r);
    return r == 0;
}

#include <ps5platform/kernel.h>
int plat_os_version(char *out, size_t cap) {   // the console's system software, as its settings show it
    struct ps5_kernel_sw_version v = {.size = sizeof v};
    if (sceKernelGetSystemSwVersion(&v) < 0) return snprintf(out, cap, "PlayStation 5") < (int)cap;
    return snprintf(out, cap, "PlayStation 5 %.*s", (int)sizeof v.text, v.text) < (int)cap;
}

// ---- local time: the console's libc and its zone (no /etc/localtime to name: plat_time_zone reports none)
int plat_localtime(int64_t unix_s, struct tm *out) {
    time_t t = (time_t)unix_s;
    return unix_s >= 0 && unix_s <= PLAT_TIME_MAX && localtime_r(&t, out) != NULL;
}

long plat_tz_west(void) {   // the standard offset, from January (no daylight saving there in the northern hemisphere)
    struct tm l;
    time_t t = 1767268800;   // 2026-01-01 12:00 UTC (no timegm for a title)
    if (!localtime_r(&t, &l)) return 0;
    return -l.tm_gmtoff;
}

int plat_time_zone(char *out, size_t cap) { return (void)out, (void)cap, 0; }

// ---- (ps5) newer platform calls
void plat_heap_trim(void) { ps5_heap_trim(); }   // p214: libps5platform exports ps5_heap_trim() (PS5_HEAP_TRIM=1)
uint64_t plat_path_write_time(const char *path) {
    struct stat st;
    return stat(path, &st) ? 0 : (uint64_t)st.st_mtim.tv_sec * 1000000000u + (uint64_t)st.st_mtim.tv_nsec;
}
