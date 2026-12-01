# tools/unit: driving a unit from scripts

Helpers for testing a build on an HX Stomp over USB without touching it: pressing its controls, reading its screen, loading
presets, sending MIDI and audio, and reading a test image's bench numbers. They wrap the repo's own tools:
- `tools/hx_input.py`: presses and knob turns;
- `tools/hx_mirror.py`: screenshots;
- `tools/hx_ctl.py`: the editor channel (presets);
- `tools/hxf_ram.py`: running a build from RAM ([RAM_RUN.md](../../RAM_RUN.md)).

Run them from the repo root. QA steps are in [QA.md](../../QA.md).

| File | Does |
| --- | --- |
| `hx.sh` | `source tools/unit/hx.sh`, then `press`, `turn`, `hold`, `shot NAME`, `waitup` (after a RAM load), `openglobal` |
| `scenario.py` | a whole unit test in one process and one USB session: `boot IMAGE [WRITES]` (RAM run, then waits), controls, `cc`, `learn`, `forget`, `exp`, `wait`, `shot LABEL`, `@macros` (`@gs`, `@mixer`, `@mixer2`, `@mainl`, `@home`), `up` first when the image already runs; returns one labelled contact sheet of the shots (`build/scenarios/RUN/sheet.png`) |
| `capture.py` | a memory snapshot for the snapshot emulator in one command: `capture.py NAME "STEPS" --state "..."` builds this checkout with the snapshot flags (HX_MEM_READ), RAM-boots it, runs scenario steps, reads all 32.3 MB (about 70-80 s) into `SNAPSHOTS/NAME/` with `snapshot.json`, `entry0.bin`, `symbols.json`, `screen.png`; `--no-boot` for the image already running ([snapshot-emulator.md](../../docs/research/m4/snapshot-emulator.md)) |
| `testpresets.py` | the standard test presets as edit-buffer files (see Test presets) |
| `models.py` | the unit's models as presets name them, read from the stock firmware: `find`, `show ID` (parameters, defaults, ranges, DSP cost), `block ID` (a default block for a preset) |
| `preset.py` | `list`, `current`, `load N` (0-based; loading the current one reloads it) |
| `stripread.py` | `bench` reads a test image's ten bench numbers off the meter strip; `bars` reads each meter's length. Needs scale-1 shots: `shot NAME 1` |
| `idlerun.sh` | with an `idle_bench.asm` image: each preset's idle, block-graph and period figures ([ddr2-speed.md](../../docs/research/sharc/ddr2-speed.md)) |
| `cc.py` | MIDI CCs, one at a time or as a sweep (`HX_MIDI_PORT` names the port) |
| `exp.py` | EXP 1/2 moves injected over USB input, optionally with a knob held (MIDI Learn) |
| `tone.py` | a sine to USB 1/2, optionally recording the USB inputs' peaks |
| `withusb.py` | runs a tool with libusb from the `libusb-package` wheel (Windows; `HX_WITHUSB=1` for `hx.sh`) |

Python packages: `pyusb` (and `libusb-package` on Windows), `mido python-rtmidi` for `cc.py`, `sounddevice numpy` for
`tone.py`.

## A typical test-image session

```sh
python3 tools/hxf_ram.py boot build/TEST.hxf --stock firmware/HX_Stomp_v3.80.0_0x103966115.hxf
source tools/unit/hx.sh && waitup
openglobal; shot g                       # look before turning: Global Settings reopens where it was left
# set a footswitch's long press to Meters (Footswitches, PAGE > to FS6 Function, turn to the end), leave, then:
press view 1.2; hold fs1                 # the meter strip at the top
shot b 1 && python3 tools/unit/stripread.py bench --top shots/b.png
```

## Test presets

Tests load their presets into the edit buffer from files (`python3 tools/hx_ctl.py load-preset FILE`), so nothing on the unit is
saved over. A test that needs a saved preset (preset-switch timing, persistence, a power-cycle) saves it from the last bank
backwards: 42C (preset index 125), 42B, 42A, 41C... (the user, 2026-11-30).

`testpresets.py` builds the standard set (`list`, `build --hxf build/IMAGE.hxf`) into `presets/` from `presets/base.json`
(an empty two-path preset) and `models.py` blocks read from the image the unit runs, so the fork's models and knobs are there.
On 2026-11-30 all nine loaded on the unit and read back exactly: thru, poly, poly_pitch, looper_1sw, looper_shuffle,
delays_reverb, nam_metronome (NAM twice, at most 2 slots), loop_gate_comp and split_ab. `models.py` builds 131 of the 142
models in the user's presets exactly; copy a real block for the cab, IR, send and return variants it lists.
Since then: gsg (the Grammatico GSG amp and preamp) and comps (one compressor per core the GR meter wraps, meters on); all
eleven load and read back. `build NAME --usb56` writes NAME_usb56.json with the Input block on USB 5/6, for a tone from the PC
(the WDM-KS recorder in DDR2 round 5 and 6, `docs/research/sharc/ddr2-speed.md`).

## Care

- **Audio and USB.** Never leave audio playing to the Stomp when it leaves USB: a RAM load, DFU, or a power-cycle. On
  Windows, Line 6's driver can crash the PC.
- **A test image can hang the unit.** A power-cycle always returns to the stock firmware: a RAM run writes nothing to flash.
- **Settings.** Loading presets and changing settings from a script changes the unit's edit buffer and globals. Save
  anything you want to keep first, and put changed globals back afterwards.
