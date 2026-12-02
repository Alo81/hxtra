# The snapshot emulator (`tests/snapemu.py`, `tools/snapshot_image.py`, `tools/unit/capture.py`)

The unit's own M4 code runs in unicorn from a memory snapshot of a running HX Stomp: Line 6's code and HXtra's hooks together,
in the state a real screen left them. Today's HXtra build is put on the snapshot first. `tests/m4emu.py` runs one HXtra module
against models of the stock functions it calls. This emulator runs the stock functions themselves. Status tags as in
[conventions.md](../conventions.md).

## How it works

- **A snapshot** [verified on unit 2026-12-01]:
  - It is taken from a RAM run of a build with `HX_MEM_READ=1` (`tools/features/mem_read.py`).
  - Memory is read over HX Edit's editor service, command 0x50 (`tools/hx_memread.py`).
  - Regions, as in `hx_memread.REGIONS`:
    - SDRAM 0x28000000, 32 MB;
    - local SRAMs 0x10000000 (128 KB) and 0x10080000 (72 KB);
    - the boot ROM 0x10400000;
    - AHB SRAM 0x20000000.
  - The regions are read while the unit runs, so a snapshot is not one instant. What the UI task holds while it waits for
    input (the page on screen, the views, the settings) stays put. Audio and USB state move.
  - Size and time: 32.3 MB in 69 to 80 s (414 to 479 KB/s, 0x10000 bytes a request). The first snapshot, forget2_mixer2, has
    16 MB of SDRAM; snapemu maps whatever `snapshot.json` lists.
- **Snapshot contents.** `SNAPSHOTS/NAME/` holds:
  - the regions (`<base>.bin`);
  - `snapshot.json`: regions with their seconds, image, build, flags, commit, state, steps, notes;
  - `entry0.bin`: the run image's Entry 0 as `tools/patch_amp.py` reads it;
  - `symbols.json`: the run build's placement record;
  - `screen.png`: the unit's screen when the read began, plus `screen_after.png` if it changed during the read.

  `SNAPSHOTS` is `HX_SNAPSHOTS`, else `F:/repos/hxtra-work/snapshots`, else `../snapshots` beside the checkout. Snapshots hold
  Line 6's code and data and the unit's settings: they stay local, are never committed and never sent anywhere. The tests skip
  without them.
- **The placement record** (`HX_SYMBOLS=FILE`, written by `tools/patch_menu.py placement`):
  - `cave`: va, size, md5;
  - `modules`: for each source path, its va, size and symbol offsets;
  - `blocks`: every block added to the cave, as `[va, size, key]`. The key is a module path, `chain 0x…` / `trampoline 0x…`
    (a shared hook by its site), `stock entry 0x…` (a `Hook`'s copied entry), or `OWNER#N` (an unnamed `p.add`, numbered
    within its feature);
  - `features`;
  - `symbols`: `{file: {name: address}}`.
- **The current build** (`tools/snapshot_image.py`):
  - The checkout is built with the snapshot's `flags` into `SNAPSHOTS/.cache/build-KEY/` (image.hxf, symbols.json, build.log,
    build.json, `unpacked/`).
  - KEY is an MD5 of the flags and of every file under `build.py`, `tools/*.py`, `tools/features/*.py` and `src/m4/**`, as the
    working tree has them. A DSP-only change (`src/sharc`) does not rebuild.
  - A build takes about 13 s (HX_ZLEVEL=0). Every other `HX_` variable of the caller is dropped. A lock folder keeps pytest
    workers to one build of a key.
  - The cache keeps the newest six builds, about 150 MB each with the entries unpacked.
  - Images are unpacked in a child process, because decompressing costs about 1 GB that a process does not give back.
- **The overlay** (`snapemu.merge`; `load(name, code)`, where code is `'current'`, `'ran'` or `PATH.hxf`):
  - **Outside HXtra's cave**, three-way, byte by byte over Entry 0's loaded segments: a byte the run left as the run image had it
    becomes the new build's; a byte the run changed stays (state).
  - **Inside the cave**, the new build's bytes. Each block is cut into spans at its symbols (`spans()`). Where the old and new
    builds have the same (block key, symbol) at the same length, the run's changed bytes are carried over.
  - **Pointers**: words anywhere in the snapshot (outside Entry 0's segments, and inside carried spans) that pointed into an old
    span are moved by that span's offset. Thumb bit 1 is kept.
  - `s.merged` reports:
    - `stock`: bytes that became the new build's outside the cave;
    - `carried`: run-changed bytes carried into the new cave;
    - `lost`: `[(module, span, bytes)]` of run-changed spans the new build no longer has at that length;
    - `moved`: pointer words moved;
    - `stray`: words still pointing into the old cave outside every carried span.

    forget2_mixer2 with today's build: stock 4, carried 28064, lost none, moved 2, stray 0.
  - Without both placement records, every byte is merged as a stock one. That is sound only when the two builds place their
    code alike.
- **The card**: `card(s, hxf)` serves the eMMC read `0x28da5354(buf, sector, count)` from the image's entries, laid out as
  `tools/hxf_ram.py` puts them. `s.card_reads` logs each read.

## Stubs and boundaries

- **Mapped**:
  - every snapshot region;
  - the peripherals `0x40000000+0x300000` and `0xe0000000+0x100000`, which read 0 and log each access to `s.io`;
  - a stack of the emulator's own at `0x2fff0000`;
  - a return address at `0x2fff8000`.
- **Calls**: `s.call(fn, r0..r3, steps=)` returns r0. It fails on an `svc` (the RTOS: a task switch or a wait), on an unmapped
  access (with the last blocks run), or on a run that does not return within `steps`.
- **Stubbed** (`snapemu.LOCKS`, `EMMC`, `STREAM_WRITE`, `FB_CLEAR`; `MIDI_OUT` by `midi_in`). Each is logged in `s.log`:

  | Address | Stub |
  | --- | --- |
  | `0x28e24a90` / `0x28e249a8` | request-word lock and unlock; return 0 |
  | `0x28e24970` / `0x28e24ae8` | widget lock and unlock; return 0 |
  | `0x28e24c00` / `0x28e24bb0` | stream (and settings mutex) lock and unlock; return 0 |
  | `0x28e24ac0` | wake a task (event flags); returns 0 |
  | `0x28da5354` | the eMMC read; served by `card()` |
  | `0x28da5708` | the eMMC write; returns 0 and changes nothing |
  | `0x28dabd9c` | a stream write (stream, bytes, n): the DSP link's messages, kept in `s.sent`; returns n |
  | `0x28db8554` | the frame clear: DMA channel 7 fills the next frame buffer (`0x28da140c`, descriptors at `0x281f28cc + 800 ×` the index `[0x281f322c]`, each word from `0x281cf818`) and waits for the done interrupt (the `svc` at `0x100008f8`); the stub runs the chain itself |
  | `0x28dacf6c` | the receiver's MIDI Thru send (port, msg), which waits on a stream no task empties (Thru is On in the snapshots); `midi_in` stubs it to return 0 |

- **No stubs were needed** for the Panel MIDI paths below: the event post `0x28db8830`, Global Settings' turn handler and the
  setter `0x28e20158`, the Edit view's PAGE▶, the page paint, the UI requests `0x28d93db4`, and the screen.
- **The deferred repaints** [verified offline, 2026-12-01]: a block parameter's knob value, a view's refresh and other UI
  changes are posted on the UI message bus `0x2845e954` (`snapemu.BUS`): the post `0x28e1e884` appends a node {next, prev, -,
  payload} to the list at `BUS + 0x24` and wakes the bus's own task (made by `0x28e1e7a8`), which no one runs here.
  `deliver(s)` does that task's work: each node unlinked, then the delivery `0x28e1e910(BUS[0x10], payload)` (`BUS[0x14]`),
  which calls every listener in the list at `BUS[0x10] + 8` (the UI's `0x28d95489`, which runs the dispatcher `0x28d94ec8`,
  and `0x28d97319`); then each node is freed to the bus's pool (`0x28e1e514(BUS[0x18], node)`, as the bus task `0x28e1e738`
  does), so a long test does not run the pool dry. `settle(s)` alternates `deliver` and `REQUESTS` until neither a message nor a
  request (the word `0x2812d27c`) is left: a view's entry re-requests the current view once (`0x28d9615c`).
- **What does not run** (found 2026-12-01):
  - **The repaint after a Global Settings value turn.** The setter stores the value (MIDI Base Channel: verified, the value word
    moved) and returns; `test_snapshot_panel.py` calls the page paint `0x28dce854(GS)` itself. Whether `settle` now shows it
    was not checked.
  - **Other tasks**: no other task runs. The 100 Hz tick, the DSP link, MIDI, USB and the LED task run only if a test calls
    their functions. An interrupt (`svc`) ends a call with an assertion.
- **Time**: loading a 32 MB snapshot with the current build's overlay takes about 0.1 to 0.4 s once the build is cached. A
  key-event round trip takes well under 0.1 s. A loaded 16 MB snapshot held about 35 MB in the process (measured); a 32 MB one more. Run snapshot tests at
  `-n 2` or less (conftest sets `OPENBLAS_NUM_THREADS=1`).

## The screen

- `screen(s)` paints the way the UI loop does: the first active view of list A (`0x281f35b8`, the bottom half's views), then of
  list B (`0x281f3d2c`, the top view). Each is `paint(fb, view)` into the frame buffer `FB0 = 0x28d1ce98` as the snapshot or the
  last paint left it, since a paint draws only what changed ([home-screen.md](home-screen.md)).
- The framebuffer is `0x25800` bytes: RGB565 with blue in the high bits, 320 columns of 240 pixels, each column bottom-up.
  `rgb(fb)` returns 240 × 320 × 3 numpy rows, the same as `hx_mirror.rgb`.
- **Verified against the unit, pixel for pixel**:
  - forget2_mixer2's three screens of the Forget dialog round trip;
  - PAGE▶ on the Edit view on home_preset78 (below the title row: the unit then showed the edited marker of a preset restore)
    and on home_loop_gate_comp (whole screen).

## The snapshots (local, 2026-12-01)

| Name | State | Build |
| --- | --- | --- |
| `forget2_mixer2` | Global Settings > Mixer page 2 (MIDI Learn: Forget), after `@mixer2` | spike-forget2 (28389ce + HX_MEM_READ), 16 MB SDRAM |
| `home_preset78` | the Edit view (firmware view 1: the signal flow) after a RAM boot, preset 78 (27A, an empty preset: the Input block selected) | mem-read-spike 4c00fdb+ (`snapshot_image` DEFAULT_FLAGS) |
| `home_loop_gate_comp` | the Edit view with `testpresets.py loop_gate_comp` (FX Loop, Noise Gate, compressor) in preset 78's edit buffer (not saved; restored afterwards) | the same |
| `gs_midi_tempo` | Global Settings > MIDI/Tempo page 1 (MIDI Base Channel, MIDI Thru, Rx MIDI Clock), `@gs; turn knob4 4` | the same |

## Capturing

```sh
source ../env.sh    # HX_STOMP_HXF for the build
HX_RAM_TOOL=../ramrun2/tools/hxf_ram.py HX_STOMP_STOCK=../stock.hxf \
  python tools/unit/capture.py gs_midi_tempo "@gs; turn knob4 4; wait 1" --state "Global Settings > MIDI/Tempo"
```

- capture.py builds the checkout with `DEFAULT_FLAGS` (HX_MEM_READ and the page5 set, `HX_NAM_SLOTS=0`, `HX_WATCHDOG=1`). A
  `HX_VAR=VALUE` argument adds or overrides a flag; `HX_VAR=` drops one.
- It then RAM-boots the build (`--writes ram` by default: nothing reaches the card), runs the
  [scenario](../../../tools/unit/README.md) steps, takes a screenshot, reads every region and writes the folder.
- A boot takes the unit off USB, so no audio may be playing. HX Edit must be closed.
- `--no-boot` reads the image already running: a second state from the same boot, after a preset load for example.
- `--image X.hxf` takes an image built elsewhere.
- Presets go into the edit buffer with `tools/hx_ctl.py load-preset`. Back up preset 78's edit buffer with `get-preset -o`
  first, and load the backup again afterwards.

## MIDI in

`midi_in(s, channel, cc, value)` hands a CC to the port-0 receiver `0x28d9b934` as the receiver task does (msg {1, -, -, -, 3,
..., [0xc] channel 0-based, [0xd] cc, [0xe] value}); the receiver checks the Base Channel and calls MIDI receive, which reaches
`um_midi` and Panel MIDI. Then `drain_keys(s)` posts every event queued in the UI key queue `0x281f3db0` as the drain task
`0x28db88a0` does (Count `0x28db9a50`, Read `0x28db9a74`, POST `0x28db8830`), and `settle(s)` runs the UI task's turns. It
returns the events posted, [(class, code, value)]. `tests/test_snapshot_panel_midi.py` uses it.

## Writing a test

```python
def test_page_right_steps_the_knob_page(snapshot):        # tests/test_snapshot_panel.py has the whole of it
    s = snapshot('home_loop_gate_comp')                    # today's build on the snapshot; skips without it
    before = snapemu.screen(s)
    s.call(0x28db8830, s.scratch(struct.pack('<BBBBi', 1, 8, 0, 0, 1)))   # PAGE▶ pressed, through the UI event post
    s.call(0x28db8830, s.scratch(struct.pack('<BBBBi', 1, 8, 0, 0, 2)))   # released
    s.call(0x28d93db4)                                     # the UI task's requests
    assert (snapemu.screen(s) != before).any()
```

- `s.sym('usb_monitor.s:ml_apply')` (or a name unique across modules) finds HXtra's symbols in the build that was put on the
  snapshot.
- `s.u8/u16/u32(addr[, value])`, `s.read/write`, `s.scratch(bytes)` (a buffer of the emulator's own), `s.stub(addr, fn)`, and
  `s.uc.hook_add(...)` for write watches.
- `code='ran'` reproduces a bug on the image it was seen on.
- Events are `{class, code, 0, 0, i32 value}` ([controls.md](controls.md)):
  - class 1 keys: 1 press, 2 release, 3 release before a hold, 5 hold;
  - class 2 knob turns (clicks).

  Post them through `0x28db8830` rather than a view's key handler: turns reach the handlers only that way.

## Tests

- `tests/test_snapshot_forget.py`: HXtra_forget_2 and HXtra_glearn_1 on the code the unit ran, with the unit's screens; today's
  code on the same state.
- `tests/test_snapshot_panel.py`:
  - PAGE▶ on the Edit view (both home snapshots, against the unit's shots `unit_page_right.png`);
  - Knob 4 to Displays;
  - Knob 1 sets the MIDI Base Channel: setting 9, four counts a step through the count `0x2823b920`, value 0-based at
    `0x2845eea8 + 0x28 * id`.
- `tests/test_snapshot_panel_midi.py`: Panel MIDI's receive path end to end: CC 38 on knob 1, another channel, CC 37's modes,
  CC 9 = 35 VIEW and 0, CC 41 in Global Settings, CC 9 = 42 FS1's hold, the audit of CC 9 = 47..51 on three views.
- `tests/test_snapshot_image.py`: the placement record, the build key, the merge on made-up memory. These need no snapshot.
- `tests/test_mem_read.py::test_no_web_build_or_release_has_it`: HX_MEM_READ is in no web or release build.
