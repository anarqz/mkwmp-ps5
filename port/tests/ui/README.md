# tests/ui

(Port World) The native UI's tests, from anarqz/mkw-recomp's `native-ui` at `1e8bfb49`, for the parts brought over
so far: the widget kit (`runtime/ui/kit`). No window, GPU or back end: a rasteriser of ImGui's draw lists draws each
page, and the result is compared with golden images.

| Folder | What it checks |
|---|---|
| [kit/](kit/README.md) | The widget kit: its logic and its gallery against the goldens |
| [harness/](harness/README.md) | The rasteriser and the golden-image comparison the tests share |
| [golden/](golden/README.md) | The golden images |
