// What the boot is doing while the game waits for its shaders and pipelines (core/boot/boot.c, gfx/vk/pipe prewarm),
// for the boot screen the present path draws meanwhile (ui/overlay/overlay_boot.cpp): which step, and how many of how
// many. The prewarm stages report; the screen only reads. Any thread.
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    BOOT_STAGE_START,     // the graphics device and the shader pack (no count yet)
    BOOT_STAGE_LOAD,      // the shader pack's programs read (gfx_shader.c preload)
    BOOT_STAGE_COMPILE,   // every program pair's shader libraries built (vk_pipe_pairs.c)
    BOOT_STAGE_BUILD,     // the pipelines earlier runs recorded built (vk_pipe_keys.c)
    BOOT_STAGE_COUNT
} BootStage;

// boot.c: the screen is wanted from begin to end (the prewarm's whole wait).
void boot_progress_begin(void);
void boot_progress_end(void);
int boot_progress_active(void);

// A stage starts: `total` units, the done count read through `done` each time the screen asks (NULL: the count given
// by boot_progress_set, 0 until then).
void boot_progress_stage(BootStage stage, uint64_t total, uint64_t (*done)(void));
void boot_progress_set(uint64_t done);

// The state now; done is at most total. 0 when the screen is not wanted.
int boot_progress_read(BootStage *stage, uint64_t *done, uint64_t *total, uint64_t *since_ms);

#ifdef __cplusplus
}
#endif
