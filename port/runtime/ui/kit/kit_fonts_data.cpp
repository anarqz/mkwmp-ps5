// Nunito (SIL Open Font License 1.1, ui/fonts/LICENSE-Nunito.txt) in the four weights the UI kit draws with, embedded
// so the UI looks the same on every system. #embed as ui/menu/menu_look.cpp does: the paths are relative to this file
// (#embed does not search the -I directories).
// Ported from MKWMP (github.com/anarqz/mkwmp, native/probe/src/ingame/fonts.c, commit 77bbef6), released under MIT in
// this repo by its author.
#include "kit_text.h"

#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wc23-extensions" // #embed in C++
static const unsigned char nunito_regular[] = {
#if defined(__has_embed)
#embed "../fonts/Nunito-Regular.ttf"
#else   // (Port World) clang 18 (the PS5's) has no #embed: tools/build/build.py writes the bytes
#include "nunito_regular_ttf.inc"
#endif
};
static const unsigned char nunito_semibold[] = {
#if defined(__has_embed)
#embed "../fonts/Nunito-SemiBold.ttf"
#else   // (Port World) clang 18 (the PS5's) has no #embed: tools/build/build.py writes the bytes
#include "nunito_semibold_ttf.inc"
#endif
};
static const unsigned char nunito_bold[] = {
#if defined(__has_embed)
#embed "../fonts/Nunito-Bold.ttf"
#else   // (Port World) clang 18 (the PS5's) has no #embed: tools/build/build.py writes the bytes
#include "nunito_bold_ttf.inc"
#endif
};
static const unsigned char nunito_extrabold[] = {
#if defined(__has_embed)
#embed "../fonts/Nunito-ExtraBold.ttf"
#else   // (Port World) clang 18 (the PS5's) has no #embed: tools/build/build.py writes the bytes
#include "nunito_extrabold_ttf.inc"
#endif
};
#pragma clang diagnostic pop
static_assert(sizeof nunito_regular > 100000, "Nunito-Regular.ttf not embedded");
static_assert(sizeof nunito_semibold > 100000, "Nunito-SemiBold.ttf not embedded");
static_assert(sizeof nunito_bold > 100000, "Nunito-Bold.ttf not embedded");
static_assert(sizeof nunito_extrabold > 100000, "Nunito-ExtraBold.ttf not embedded");

namespace kit {

FontData EmbeddedNunito(Weight weight) {
    switch (weight) {
    case Weight::Regular: return {nunito_regular, sizeof nunito_regular};
    case Weight::SemiBold: return {nunito_semibold, sizeof nunito_semibold};
    case Weight::Bold: return {nunito_bold, sizeof nunito_bold};
    default: return {nunito_extrabold, sizeof nunito_extrabold};
    }
}

} // namespace kit
