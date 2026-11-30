# hx.sh: shell helpers for driving an HX Stomp on USB from a script (source it from the repo root).
#   press CONTROL [WAIT]       a button or footswitch (tools/hx_input.py names: page_left, page_right, knob2, view, fs1, ...;
#                              join two with + to press them together)
#   turn KNOB COUNT [WAIT]     turn a knob COUNT clicks (negative: left); a menu step is 4 clicks on most pages
#   hold CONTROL               a long press (a footswitch's FS6..FS10 function)
#   shot NAME                  the screen to shots/NAME.png at scale 2 (tools/hx_mirror.py)
#   waitup                     wait (up to 3 min) until the screen answers, after a RAM load
#   openglobal                 Global Settings (it reopens at the section it was last left at: check with a shot)
# PY: the Python to run (default python3). On Windows, pyusb may not find libusb on its own: set HX_WITHUSB=1 to run the
# tools through tools/unit/withusb.py, which takes libusb from the libusb-package wheel.
PY=${PY:-python3}
_hx() { if [ -n "$HX_WITHUSB" ]; then $PY tools/unit/withusb.py "$@"; else $PY "$@"; fi; }
mkdir -p shots
press() { _hx tools/hx_input.py press "$1" >/dev/null; sleep "${2:-0.5}"; }
turn() { _hx tools/hx_input.py turn "$1" "$2" >/dev/null; sleep "${3:-0.5}"; }
hold() { _hx tools/hx_input.py hold "$1" >/dev/null; sleep "${2:-0.5}"; }
shot() { sleep 0.5; _hx tools/hx_mirror.py shot "shots/$1.png" --scale "${2:-2}" >/dev/null; }
waitup() { for i in $(seq 1 60); do _hx tools/hx_mirror.py shot shots/_boot.png >/dev/null 2>&1 && return 0; sleep 3; done; return 1; }
openglobal() { press page_left+page_right 0.8; press page_right 0.8; press knob2 1.2; }
