// Between perf.c (frame timing, always built) and the OS's sampling profiler (prof_win.c on Windows).
#pragma once
#include <stdint.h>
// (MKWMP) mkw-recomp's MKWMP_SIMTRACE events (core/diag/simtrace.c upstream, not in this tree): the backported code
// keeps its calls as upstream has them, and they cost nothing here.
static inline void simtrace(const char *ev, uint64_t a, uint64_t b, uint64_t c) { (void)ev, (void)a, (void)b, (void)c; }

extern volatile uint32_t prof_render_tid;   // the thread that presents (perf_present)
extern volatile uint32_t prof_main_tid;     // the guest main thread (perf_main_thread)
extern volatile uint32_t prof_replay_tid;   // the asynchronous replay (perf_replay_thread): its waits hold up the frame too

// The sampler; perf.c's weak versions do nothing.
int prof_sampler_start(void);               // MKWMP_PROFILE: starts sampling; 1 when it runs
void prof_sampler_write(void);              // writes the profile once (prof_write)
void prof_sampler_frame(uint64_t frame, uint64_t now, uint64_t d);   // every present; d: the interval, 0 on the first
