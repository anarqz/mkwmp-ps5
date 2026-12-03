#!/bin/sh
# MKWMP-PS5 Builder on Linux. The build runs as root: start it with sudo, or as yourself and give your password to
# pkexec when the build starts.
#   ./builder/mkwmp-ps5-builder.sh      or      sudo ./builder/mkwmp-ps5-builder.sh
cd "$(dirname "$0")" || exit 1
command -v python3 >/dev/null || { echo "Python 3 is needed: sudo apt install python3 python3-tk" >&2; exit 1; }
python3 -c 'import tkinter' 2>/dev/null || { echo "tkinter is needed: sudo apt install python3-tk" >&2; exit 1; }
exec python3 mkwmp_ps5_builder.py "$@"
