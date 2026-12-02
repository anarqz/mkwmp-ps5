// The boot screen (overlay_boot.h), in the kit's tokens as the overlay's pages are (ui/kit/kit_theme.h): the theme's
// background over the whole stage, and one card in the middle (the modal's width and look): a spinner and the title,
// the step at work and which of the three it is, a bar on the progress track in the accent, the percentage and the
// count as "done / total", and a note that only a first start takes this long. Before the first count (the graphics
// device starting) the bar runs as an indeterminate strip.
#include "overlay_boot.h"

#include <cmath>
#include <cstdio>

namespace overlay {

void DrawBoot(kit::Ui &ui, const BootText &text, const BootState &st) {
    const kit::Palette &p = ui.theme.pal;
    const kit::Metrics &m = ui.theme.m;
    const kit::TypeScale &type = ui.theme.type;
    const float W = ui.W(), H = ui.H();
    ui.RectFill(0, 0, W, H, p.background);

    const float pad = 64, cw = m.modal_width, x0 = (W - cw) / 2, x1 = x0 + cw;
    const float title_h = type.title * 1.364f, line_h = type.body_line, bar_h = 14, gap = 28;
    const float inner = cw - 2 * pad;
    const auto note = ui.Lines(kit::Weight::Regular, type.caption, text.note, inner);
    const float note_h = static_cast<float>(note.size()) * type.caption_line;
    const float ch = pad + title_h + gap + line_h + 18 + bar_h + 18 + line_h + gap + note_h + pad;
    const float y0 = (H - ch) / 2;
    ui.RectFill(x0, y0, x1, y0 + ch, p.surface, m.radius_sheet);
    ui.RectLine(x0, y0, x1, y0 + ch, p.rule, m.radius_sheet, m.rule);

    // the title, after a spinner: something moves even while a count stands still
    float y = y0 + pad;
    ui.Spinner(x0 + pad + m.spinner / 2, y + title_h / 2, m.spinner);
    ui.TextFit(kit::Weight::SemiBold, type.title, x0 + pad + m.spinner + 24, y, p.text, text.title, inner - m.spinner - 24);
    y += title_h + gap;

    // the step at work at the left, which of the three at the right
    const int stage = st.stage < 0 || st.stage >= 4 ? 0 : st.stage;
    std::string step;
    if (stage > 0) {   // the translation's two %d, in their order (no printf of a catalog text)
        const int nums[2] = {stage, st.stages - 1};
        int used = 0;
        for (size_t i = 0; i < text.step.size(); ++i) {
            if (used < 2 && text.step.compare(i, 2, "%d") == 0) {
                step += std::to_string(nums[used++]);
                ++i;
            } else {
                step += text.step[i];
            }
        }
    }
    const float step_w = step.empty() ? 0 : ui.TextWidth(kit::Weight::Regular, type.caption, step);
    ui.TextFit(kit::Weight::SemiBold, type.body, x0 + pad, y, p.text, text.stages[stage], inner - step_w - 24);
    if (!step.empty())
        ui.Text(kit::Weight::Regular, type.caption, x1 - pad - step_w, y + (type.body - type.caption) / 2, p.text_muted, step);
    y += line_h + 18;

    // the bar: the track, then the part done in the accent; no count yet, a strip that sweeps across
    const float bx0 = x0 + pad, bx1 = x1 - pad, bw = bx1 - bx0;
    ui.RectFill(bx0, y, bx1, y + bar_h, p.track, bar_h / 2);
    if (st.total) {
        const float k = static_cast<float>(static_cast<double>(st.done) / static_cast<double>(st.total));
        if (k > 0) ui.RectFill(bx0, y, bx0 + std::fmax(bar_h, bw * k), y + bar_h, p.accent, bar_h / 2);
    } else {
        const float strip = bw * 0.28f, t = static_cast<float>(ui.Now() % 1600) / 1600.0f;
        const float sx0 = std::fmax(bx0, bx0 - strip + (bw + strip) * t), sx1 = std::fmin(bx1, bx0 + (bw + strip) * t);
        if (sx1 - sx0 > bar_h) ui.RectFill(sx0, y, sx1, y + bar_h, p.accent, bar_h / 2);
    }
    y += bar_h + 18;

    // the percentage at the left, the count at the right: "done / total", the real numbers
    if (st.total) {
        char pct[16], count[64];
        std::snprintf(pct, sizeof pct, "%d%%", static_cast<int>(st.done * 100 / st.total));
        std::snprintf(count, sizeof count, "%llu / %llu", static_cast<unsigned long long>(st.done),
                      static_cast<unsigned long long>(st.total));
        ui.Text(kit::Weight::Bold, type.body, x0 + pad, y, p.accent, pct);
        const float cw2 = ui.TextWidth(kit::Weight::SemiBold, type.body, count);
        ui.Text(kit::Weight::SemiBold, type.body, x1 - pad - cw2, y, p.text, count);
    }
    y += line_h + gap;

    ui.TextWrap(kit::Weight::Regular, type.caption, x0 + pad, y, p.text_muted, text.note, inner, type.caption_line);
}

} // namespace overlay
