# runtime/sdk/swkbd

Software keyboard.

| File | What it is |
|---|---|
| `swkbd.c`, `swkbd.h`, `swkbd_sdl.c` | Software keyboard: the SDK's logic and its front end; a request for a number or a code opens the overlay's number pad (`ui/menu/text_entry.h`), any other takes its starting text |
| `swkbd_ps5.c` | (ps5) The front end on the console, as `swkbd_sdl.c`'s (Port World, from anarqz/mkw-recomp): a code opens the native overlay's number pad, any other request its keyboard (the kit's), worked with the controller; before, every request was answered cancelled |
