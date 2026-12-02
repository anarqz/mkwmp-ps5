// The boot screen in the native UI's look (overlay_boot.cpp): what the player sees while the game waits for its shaders
// and pipelines (core/boot/boot_progress.h). Drawn by overlay_host.cpp overlay_boot_frame on a kit::Ui of its own.
#pragma once

#include <cstdint>
#include <string>

#include "kit.h"

namespace overlay {

struct BootText {
    std::string title, note, step;   // step: "Step %d of %d"
    std::string stages[4];           // boot_progress.h BootStage's names
};

struct BootState {
    int stage = 0, stages = 4;       // BootStage; the count includes BOOT_STAGE_START, which has no step
    uint64_t done = 0, total = 0;
};

// The whole stage: the page's background, and a card in the middle with the title, the stage, its bar and its count.
void DrawBoot(kit::Ui &ui, const BootText &text, const BootState &state);

} // namespace overlay
