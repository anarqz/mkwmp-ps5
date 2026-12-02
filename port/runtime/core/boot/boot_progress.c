// The boot's progress (boot_progress.h): one stage at a time, under a lock; the count is read from the stage's own
// counter when the screen asks, so the workers add no work of their own for it.
#include "boot_progress.h"

#include "platform/platform.h"

static PlatMutex g_lock = PLAT_MUTEX_INIT;
static struct {
    int active;
    BootStage stage;
    uint64_t total, done;
    uint64_t (*count)(void);
    uint64_t since_ms;   // plat_now_ms() at begin
} B;

void boot_progress_begin(void) {
    plat_mutex_lock(&g_lock);
    B.active = 1, B.stage = BOOT_STAGE_START, B.total = B.done = 0, B.count = NULL, B.since_ms = plat_now_ms();
    plat_mutex_unlock(&g_lock);
}

void boot_progress_end(void) {
    plat_mutex_lock(&g_lock);
    B.active = 0, B.count = NULL;
    plat_mutex_unlock(&g_lock);
}

int boot_progress_active(void) {
    plat_mutex_lock(&g_lock);
    int a = B.active;
    plat_mutex_unlock(&g_lock);
    return a;
}

void boot_progress_stage(BootStage stage, uint64_t total, uint64_t (*done)(void)) {
    plat_mutex_lock(&g_lock);
    B.stage = stage, B.total = total, B.done = 0, B.count = done;
    plat_mutex_unlock(&g_lock);
}

void boot_progress_set(uint64_t done) {
    plat_mutex_lock(&g_lock);
    B.done = done, B.count = NULL;
    plat_mutex_unlock(&g_lock);
}

int boot_progress_read(BootStage *stage, uint64_t *done, uint64_t *total, uint64_t *since_ms) {
    plat_mutex_lock(&g_lock);
    int a = B.active;
    *stage = B.stage, *total = B.total, *since_ms = B.since_ms;
    uint64_t d = B.count ? B.count() : B.done;   // the counters are the workers' own, read without their locks
    *done = d > B.total ? B.total : d;
    plat_mutex_unlock(&g_lock);
    return a;
}
