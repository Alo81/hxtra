# Panel MIDI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** MIDI on the Base Channel drives the HX Stomp's panel controls after the Helix Stadium's map (CC 9, 37, 38–42), behind
a "Panel MIDI Off/On" setting on the Mixer section's second page.

**Architecture:** A new M4 module `src/m4/panel_midi.s` with one entry, `pm_cc`, which `um_midi` (`src/m4/usb_monitor.s`, owner
of MIDI receive's call at `0x28d9b91a`) asks first. `pm_cc` does each control the stock way: the stock global-CC switch
`0x28d9b120(cc, value)` where stock already has the function (knobs 1–3, MODE, preset up/down, tuner), and otherwise key-queue
events exactly as USB input puts them (`0x28db88fc`), which the UI task posts like a real press. FS6–FS10 go through a private
key code that `lp_event` (`src/m4/long_press.s`) turns into `virtual_press`.

**Tech Stack:** ARM Thumb-2 assembly (GNU as), the Python feature builders in `tools/features/`, pytest with `tests/m4emu.py`
(stubbed) and the `snapshot` fixture (`tests/snapemu.py`, stock code from a unit memory dump).

**Spec:** `docs/research/features/panel-midi.md` (the user's answers 1–14, Firmware findings, Build plan item 1).

## Global Constraints

- Panel MIDI listens on the MIDI Base Channel only. MIDI receive already filters by channel before `um_midi`, so nothing extra is needed.
- Setting: `mixer_page.panel_midi`, values `Off` (default), `On`; label `b'Panel\nMIDI'` (it shows "MIDI" over "Panel", like
  Learn's); Mixer section page 2, slot 2 (`PAGES[1] = ('mixer_page.learn_clear', 'mixer_page.panel_midi', None)`).
- Storage: virtual ID `0x111`, `STORE` byte 9, 1 bit (`tools/setting_ids.py`). This leaves store bytes 10..31 for the stereo
  mixer, which takes the next free ones.
- With Panel MIDI Off, every CC behaves exactly as today.
- MIDI Learn never binds CC 9, 11–20 or 37–42, whether Panel MIDI is On or Off (decision 14). A learned table byte on one of
  those CCs is ignored.
- Built whenever MIDI Learn is (`LEARN`: mixer + HXtra store + virtual settings engine). Without `long_press`, CC 9 = 47–51 do nothing.
- Never put a key event when the queue has fewer than `SPARE` = 64 free bytes plus the group's events (the put stops the unit
  with fewer than 8). Drop the whole group instead; never sleep in MIDI receive's task.
- CC map (the user's answers 1, 2, 3, 7, 11, 12; Save and Preset List are the planner's calls, marked ★):

  | CC | Value | Does | How |
  | --- | --- | --- | --- |
  | 9 | 0 | Play view, from any view | `REQUEST_VIEW(0)`, `REQUEST_PANEL(1)` (as `long_press.s` `go_home`) |
  | 9 | 3 | Save ★: opens the Save Preset screen, never writes | keys VIEW+ACTION chord |
  | 9 | 5 / 6 | PAGE◀ / PAGE▶ | key 7 / 8 click |
  | 9 | 12 / 13 | Preset down / up | `GLOBAL_CC(72, 0)` / `GLOBAL_CC(72, 127)` |
  | 9 | 14 | Preset List ★: only while the Play view shows | Upper Knob press (key 3 click) |
  | 9 | 34 | Tuner toggle | `GLOBAL_CC(68, 127)` |
  | 9 | 35 / 36 | VIEW / ACTION | key 5 / 6 click |
  | 9 | 37–39 | Knob 1–3 press | key 0–2 click |
  | 9 | 40 / 41 | Upper / Lower Knob press | key 3 / 4 click |
  | 9 | 42–46 | Hold FS1–FS5 | key 12–16: press (1), hold (5), release (2) |
  | 9 | 47–51 | Press FS6–FS10 | key `VKEY_FIRST` + n press (1), taken by `lp_event` |
  | 9 | any other | nothing (taken) | |
  | 37 | 0–3 | Footswitch Mode: 0 Stomp, 1 Scroll, 2 Preset, 3 Snapshot | `GLOBAL_CC(71, v)` (or a mapped value: Task 5) |
  | 38–40 | 0–127 | Knobs 1–3, absolute | `GLOBAL_CC(75 + cc − 38, v)` |
  | 41 / 42 | 0–127 | Upper / Lower Knob, relative: `v − 64` clicks (65–127 clockwise, 0–63 anticlockwise, 64 none) | class 2 event, code 3 / 4, value `v − 64` |

  A click is press (type 1) then release (type 2). The chord is VIEW press, ACTION press, VIEW release, ACTION release. Events are
  `{class, code, 0, 0, u32 value}` (8 bytes), as `tools/hx_input.py` `event()` builds them.
- Addresses (3.80): `GLOBAL_CC` = `0x28d9b120`, `KEY_PUT` = `0x28db88fc`, `KEY_ROOM` = `0x28db9a58` (queue → free bytes),
  `QUEUE` = `0x281f3db0`, `REQUEST_VIEW` = `0x28d96320`, `REQUEST_PANEL` = `0x28d9638c`, `CURRENT_VIEW` = `0x28128260` (byte;
  0 = Play View, 1 = Edit view). Call each with bit 0 set. `VKEY_FIRST` = 32 (codes 32..36: no real control uses them; real codes are 0..16).

## Review Focus

1. **Two CCs in quick succession** (a controller sending CC 9 = 35 twice within one UI pass). The queue drops a class-1 event equal
   to one still queued, so the second click can be lost. Expected: no crash and no stuck key (never a press without its release).
   Test: Task 3's `test_a_click_puts_press_and_release_together_or_nothing`.
2. **A flood with the queue nearly full** (a controller sweeping CC 41). Expected: events dropped, the unit keeps running. Test:
   Task 3's `test_a_full_queue_drops_the_group_and_never_puts`.
3. **Panel MIDI Off with a rig already using CC 9 or 37–42** for Controller Assign. Expected: exactly today's behaviour. Test:
   Task 2's `test_off_passes_every_panel_cc_on_unchanged`.
4. **A CC on another channel** than the Base Channel. Expected: ignored, as stock. Test: Task 6's
   `test_a_panel_cc_on_another_channel_does_nothing`.
5. **CC 9 = 14 or a knob press outside the view it makes sense in** (Preset List from Global Settings). Expected: nothing harmful.
   Test: Task 3's `test_preset_list_only_on_the_play_view`.

---

### Task 1: The setting, and Learn refusing the fixed-map CCs

**Files:**
- Modify: `tools/setting_ids.py` (VIRTUAL: add `(0x111, STORE, 9, 1, 'mixer_page.panel_midi', 'Panel MIDI Off/On')`)
- Modify: `tools/features/mixer_page.py` (SETTINGS gets `Setting('panel_midi', b'Panel\nMIDI', (b'Off', b'On'))`; PAGES page 2 slot 2)
- Modify: `src/m4/usb_monitor.s` (`ml_cc`)
- Test: `tests/test_mixer_page.py`, `tests/test_usb_monitor.py`

**Interfaces:**
- Produces: `SETTING_MIXER_PAGE_PANEL_MIDI` (the generated `.equ`, as `SETTING_MIXER_PAGE_LEARN_CLEAR` is), with `_MAX` 1 and
  `_DEFAULT` 0; `ml_cc` unchanged in signature (r0 source → r0 ID or 0).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_mixer_page.py
def test_panel_midi_is_page_2_slot_2_off_by_default():
    assert mp.PAGES[1] == ('mixer_page.learn_clear', 'mixer_page.panel_midi', None)
    s = {x.key: x for x in mp.SETTINGS}['panel_midi']
    assert s.values == (b'Off', b'On') and s.default == 0 and s.label == b'Panel\nMIDI'
    assert setting_ids.packing()[0x111] == (setting_ids.STORE, 9, 1)

# tests/test_usb_monitor.py
@pytest.mark.parametrize('cc', [9, 11, 15, 20, 37, 40, 42])
def test_a_held_setting_never_takes_a_fixed_map_cc(learn, cc):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(LEVEL_IDS[9])
    learn.midi(cc, 100)
    assert learn.held() == LEVEL_IDS[9] and learn.puts == [], 'still held, nothing bound'
    assert tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == cc, 'went on to the stock'
    learn.midi(21, 100)
    assert learn.puts[-1][21] == LEVEL_IDS[9] - B, 'the next allowed CC binds'

def test_a_learned_byte_on_a_fixed_map_cc_is_ignored(learn):
    learn.table = bytes(9) + bytes([LEVEL_IDS[0] - B]) + bytes(120)     # a store written by an older build
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.midi(9, 127)
    assert learn.stored == [] and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == 9
```

(`learn.table` is the store record the fixture's `hs_get` stub returns. If `LearnMonitor` has no such knob, add it beside `gets`.)

- [ ] **Step 2: Run them to see them fail**

Run: `source ../env.sh; ../venv/Scripts/python.exe -m pytest -q -n auto -p no:cacheprovider tests/test_mixer_page.py tests/test_usb_monitor.py -k "panel_midi or fixed_map"`
Expected: FAIL (no `panel_midi` setting; CC 9 binds).

- [ ] **Step 3: Implement.** Add the setting and the ID. In `ml_cc`, before the held-binding and the table lookup, return 0
  for a source in {9, 11..20, 37..42}. Use a 128-bit mask (`.word` ×4) tested with the CC; EXP sources (`ML_EXP`+) are never refused.

- [ ] **Step 4: Run Step 2's command, then `tests/test_setting_ids*` or whatever test covers `virtual_problems`** (grep `virtual_problems` in tests/). Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "Panel MIDI: the setting (Mixer page 2), and Learn never binds CC 9, 11-20, 37-42"`

### Task 2: `panel_midi.s` and the stock-switch CCs

**Files:**
- Create: `src/m4/panel_midi.s`
- Modify: `src/m4/usb_monitor.s` (`um_midi`: call `PM_CC` first, `.if PANEL`)
- Modify: `tools/features/usb_monitor.py` (assemble `src/m4/panel_midi.s` with `p.module` before `usb_monitor.s` when `learn`;
  pass `.equ PANEL, 1` and `.equ PM_CC, <pm_cc | 1>` through `io_mix_inc`, else `PANEL, 0`)
- Test: `tests/test_panel_midi.py` (new)

**Interfaces:**
- Consumes: `SETTING_MIXER_PAGE_PANEL_MIDI` (Task 1), `hxtra_setting_get(id, max, default) -> value`, as other modules call it.
- Produces: `pm_cc(r0 cc, r1 value 0..127) -> r0 1 when Panel MIDI took the CC, 0 to go on as today`. `um_midi` turns its float
  position back into 0..127 with `round(position * 127)` before the call (r5 holds the float bits). It returns at once on 1.
  Test fixture `panel` in `tests/test_panel_midi.py`: `LearnMonitor` (imported from `test_usb_monitor`) plus these attributes:
  `panel.globals` (a list of `(cc, value)` per `GLOBAL_CC` call), `panel.keys` (a list of the 8 bytes at r0 per `KEY_PUT` call),
  `panel.views` (`('view', n)` / `('panel', n)` per `REQUEST_VIEW` / `REQUEST_PANEL` call), `panel.room` (what the `KEY_ROOM`
  stub returns, default 8000), `panel.current_view` (the byte at `CURRENT_VIEW`, default 0, the Play View) and `panel.on` (the setting's value).

- [ ] **Step 1: Write the failing tests**

```python
def test_off_passes_every_panel_cc_on_unchanged(panel):
    for cc in (9, 37, 38, 41, 42):
        panel.midi(cc, 100)
        assert tuple(panel.m.calls(CONTROLLERS_CC)[-1])[2] == cc
    assert panel.globals == [] and panel.keys == [] and panel.views == []

@pytest.mark.parametrize('cc, value, call', [(38, 0, (75, 0)), (39, 64, (76, 64)), (40, 127, (77, 127)),
                                             (37, 0, (71, 0)), (37, 3, (71, 3)),
                                             (9, 12, (72, 0)), (9, 13, (72, 127)), (9, 34, (68, 127))])
def test_stock_switch_ccs(panel, cc, value, call):
    panel.on = 1
    stock = len(panel.m.calls(CONTROLLERS_CC))
    panel.midi(cc, value)
    assert panel.globals == [call] and len(panel.m.calls(CONTROLLERS_CC)) == stock

def test_cc37_past_3_and_unused_cc9_values_are_taken_and_do_nothing(panel):
    panel.on = 1
    for cc, v in ((37, 4), (37, 127), (9, 1), (9, 2), (9, 33), (9, 52), (9, 127)):
        panel.midi(cc, v)
    assert panel.globals == [] and panel.keys == [] and panel.m.calls(CONTROLLERS_CC) == []

def test_cc9_0_asks_for_the_play_view(panel):
    panel.on = 1
    panel.midi(9, 0)
    assert panel.views == [('view', 0), ('panel', 1)]

def test_other_ccs_still_reach_learn_and_the_window(panel):
    panel.on, panel.mix, panel.cc = 1, 1, 1
    panel.send(CTX, APP, 0, MAIN)
    panel.midi(82, 127)
    assert panel.stored[-1] == (LEVEL_IDS[0], 73)
```

- [ ] **Step 2: Run** `... -m pytest -q -p no:cacheprovider tests/test_panel_midi.py`. Expected: FAIL (no module/fixture).

- [ ] **Step 3: Implement `pm_cc`** in `src/m4/panel_midi.s` with the Global Constraints' table: a setting check first (Off →
  0), then dispatch on the CC. For CC 9, a byte table indexed by value (0..51) giving an action code is clearer than a compare
  chain. The `um_midi` change goes under `.if PANEL`.

- [ ] **Step 4: Run Step 2's command, plus `tests/test_usb_monitor.py`.** Expected: PASS, and nothing in `test_usb_monitor.py` changes.

- [ ] **Step 5: Commit** `git commit -m "Panel MIDI: pm_cc, knobs 1-3, MODE, preset up/down, tuner and the Play view through the stock paths"`

### Task 3: Key-queue events (buttons, presses, holds, Upper/Lower turns)

**Files:**
- Modify: `src/m4/panel_midi.s`
- Test: `tests/test_panel_midi.py`

**Interfaces:**
- Produces (internal): `pm_keys(r0 address of N events, r1 N) -> r0 1 if put, 0 if dropped`. It checks
  `KEY_ROOM(QUEUE) >= SPARE + 8 * N` once, then calls `KEY_PUT` for each event. Event groups are constant tables in the
  module, except a turn, which is built on the stack.

- [ ] **Step 1: Write the failing tests**

```python
def ev(cls, code, value): return bytes([cls, code, 0, 0]) + struct.pack('<i', value)
def click(code): return [ev(1, code, 1), ev(1, code, 2)]

@pytest.mark.parametrize('value, events', [
    (5, click(7)), (6, click(8)), (35, click(5)), (36, click(6)),
    (37, click(0)), (38, click(1)), (39, click(2)), (40, click(3)), (41, click(4)),
    (3, [ev(1, 5, 1), ev(1, 6, 1), ev(1, 5, 2), ev(1, 6, 2)]),
    *[(42 + n, [ev(1, 12 + n, 1), ev(1, 12 + n, 5), ev(1, 12 + n, 2)]) for n in range(5)],
    *[(47 + n, [ev(1, 32 + n, 1)]) for n in range(5)]])
def test_cc9_key_events(panel, value, events):
    panel.on = 1
    panel.midi(9, value)
    assert panel.keys == events

@pytest.mark.parametrize('cc, value, events', [(41, 65, [ev(2, 3, 1)]), (41, 127, [ev(2, 3, 63)]), (41, 63, [ev(2, 3, -1)]),
                                               (41, 0, [ev(2, 3, -64)]), (42, 70, [ev(2, 4, 6)]), (41, 64, []), (42, 64, [])])
def test_upper_and_lower_knob_relative_turns(panel, cc, value, events):
    panel.on = 1
    panel.midi(cc, value)
    assert panel.keys == events

def test_preset_list_only_on_the_play_view(panel):
    panel.on = 1
    panel.current_view = 3            # Global Settings
    panel.midi(9, 14)
    assert panel.keys == []
    panel.current_view = 1            # Play
    panel.midi(9, 14)
    assert panel.keys == click(3)

def test_a_full_queue_drops_the_group_and_never_puts(panel):
    panel.on = 1
    panel.room = 64 + 8 * 3 - 1        # one byte short of a hold's three events
    panel.midi(9, 42)
    assert panel.keys == []
    panel.room = 64 + 8 * 3
    panel.midi(9, 42)
    assert len(panel.keys) == 3

def test_a_click_puts_press_and_release_together_or_nothing(panel):
    panel.on = 1
    panel.room = 64 + 8                # room for one event, not two
    panel.midi(9, 35)
    assert panel.keys == [], 'never a press without its release'
```

- [ ] **Step 2: Run** `tests/test_panel_midi.py -k "key_events or turns or preset_list or queue or click"`. Expected: FAIL.

- [ ] **Step 3: Implement** `pm_keys` and the CC 9 / 41 / 42 actions.

- [ ] **Step 4: Run all of `tests/test_panel_midi.py`.** Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "Panel MIDI: buttons, knob presses, footswitch holds and Upper/Lower turns as key-queue events"`

### Task 4: FS6–FS10 through `lp_event`

**Files:**
- Modify: `src/m4/long_press.s` (`lp_event`)
- Test: `tests/test_long_press.py`

**Interfaces:**
- Consumes: key events `{1, 32 + n, 0, 0, 1}` from Task 3.
- Produces: `lp_event` takes a class-1 event with code `VKEY_FIRST`..`VKEY_FIRST + 4` (`.equ VKEY_FIRST, 32`; type 1 runs
  `virtual_press(n)`, other types do nothing) and never passes it to the stock handler. `virtual_press` runs with r7 = 0
  (footswitch 1's state borrowed for the stock press/release pair, as a hold of FS1 set to FS6..FS10 would).

- [ ] **Step 1: Write the failing tests** (in the style of `test_tap_with_a_hold_action_toggles_on_the_click`, with the `h` fixture)

```python
@pytest.mark.parametrize('n', range(5))
def test_a_virtual_key_press_runs_its_fs6_to_fs10_function(h, n):
    h.function(n, STOMP)                      # FS6+n Function = Stomp: toggles the blocks on MIDI CC 20 + n
    h.event(1, 32 + n, 1)
    assert h.toggled == [20 + n] and h.stock_events == []
    h.event(1, 32 + n, 2)
    assert h.toggled == [20 + n] and h.stock_events == [], 'the release does nothing and stays ours'
```

(`h.function`, `h.toggled`, `h.stock_events`: use the names `test_long_press.py`'s fixture already has for these, or add
them there.)

- [ ] **Step 2: Run** `tests/test_long_press.py -k virtual_key`. Expected: FAIL.

- [ ] **Step 3: Implement.** In `lp_event`, after the class check and before the `FS1_CODE` range test, handle `VKEY_FIRST`..+4.

- [ ] **Step 4: Run all of `tests/test_long_press.py` and `tests/test_panel_midi.py`.** Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "long press: private key codes 32..36 press FS6..FS10 (Panel MIDI's CC 9 = 47..51)"`

### Task 5: The whole path on the snapshot emulator

**Files:**
- Modify: `tests/snapemu.py` (helpers `midi_in(s, channel, cc, value)` and `drain_keys(s)`)
- Create: `tests/test_snapshot_panel_midi.py`
- Maybe modify: `src/m4/panel_midi.s` (CC 37's value map, if the test finds setting 21's order differs)

**Interfaces:**
- `midi_in(s, channel, cc, value)`: builds the receiver's message (`msg[0] = 1`, `msg[4] = 3`, `msg[0xc]` = 0-based channel,
  `msg[0xd]` cc, `msg[0xe]` value) in scratch memory and calls receiver 0, `0x28d9b934(0, msg)`. Then it calls
  `drain_keys(s)` and the UI requests (`0x28d93db4`).
- `drain_keys(s)`: pops every queued 8-byte event from the key queue `0x281f3db0` and posts each with `0x28db8830`, as the
  drain `0x28db88a0` does. Read the ring's read and write offsets off `0x28db88a0` and `0x28db9a50` first (the drain itself
  blocks on its semaphore, so don't call it).
- Panel MIDI On in the snapshot: through the build's `hxtra_setting_set` (`s.sym`), then reload nothing (the setting is read at each CC).

- [ ] **Step 1: Write the failing tests** (snapshots `home_preset78`, `gs_midi_tempo`; Base Channel 1 = 0 in both, as `test_snapshot_panel.py` checks)

```python
def test_cc38_turns_knob1s_parameter_on_the_play_view(snapshot):        # the shown block's first knob value changes
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    midi_in(s, 0, 38, 0)
    rows, _ = changed(before, snapemu.screen(s))
    assert rows.start >= 120, 'only the knob area'

def test_a_panel_cc_on_another_channel_does_nothing(snapshot):
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    midi_in(s, 5, 38, 0)
    midi_in(s, 5, 9, 35)
    assert changed(before, snapemu.screen(s)) is None and s.u8(CURRENT_VIEW) == PLAY

@pytest.mark.parametrize('value, mode', [(0, 'Stomp'), (1, 'Scroll'), (2, 'Preset'), (3, 'Snapshot')])
def test_cc37_sets_the_footswitch_mode(snapshot, value, mode):
    s = on(snapshot('home_preset78'))
    midi_in(s, 0, 37, value)
    assert footswitch_mode(s) == MODES[mode]     # setting 21 through SETTING_GET; MODES from the PAGE◀/▶ order (controls.md)

def test_cc9_35_opens_the_edit_view_and_cc9_0_comes_back(snapshot):
    s = on(snapshot('home_preset78'))
    midi_in(s, 0, 9, 35)
    assert s.u8(CURRENT_VIEW) != PLAY
    midi_in(s, 0, 9, 0)
    assert s.u8(CURRENT_VIEW) == PLAY

def test_cc41_steps_global_settings_sections(snapshot):
    s = on(snapshot('gs_midi_tempo'))
    midi_in(s, 0, 41, 65)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (5, 0), 'Displays, as knob4 +1 does'

def test_cc9_42_holds_fs1(snapshot):          # with FS1's Hold at its default the stock hold acts; record what the screen shows
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    midi_in(s, 0, 9, 42)
    assert changed(before, snapemu.screen(s)) is not None
```

`MODES` starts as `{'Stomp': 0, 'Scroll': 1, 'Preset': 2, 'Snapshot': 3}`. If the screen and the setting show a different order,
correct `MODES` from what the emulator shows. Then make `pm_cc` map the Stadium value to the setting value with a 4-byte table,
so CC 37 = 1 is still Scroll (the user's answer 3).

- [ ] **Step 2: Run** `tests/test_snapshot_panel_midi.py`. Expected: FAIL (no helpers), or skip if the snapshots are missing. If
  they skip, stop and report: the snapshots live in `F:/repos/hxtra-work/snapshots/`.

- [ ] **Step 3: Implement the helpers, and the CC 37 map if needed.**

- [ ] **Step 4: Run** `tests/test_snapshot_panel_midi.py tests/test_snapshot_panel.py`. Expected: PASS.

- [ ] **Step 5: Commit** `git commit -m "Panel MIDI on the snapshot emulator: the receive path end to end"`

### Task 6: Image, unit check, docs

**Files:**
- Modify: `docs/research/features/panel-midi.md` (Status → built, a "Tests" and "On the unit" section with the run name and image MD5)
- Modify: `docs/research/open-items.md` (Now block)

- [ ] **Step 1: Full suite once** (no other heavy run on the PC): `... -m pytest -q -n auto -p no:cacheprovider`. Expected: all pass (snapshot tests may skip).

- [ ] **Step 2: Build** from `F:/repos/hxtra-work`: `HX_NAM_SLOTS=0 HX_WATCHDOG=1 bash build_img2.sh <commit> HXtra_panel_midi_1`, with
  the flags the current dev image uses (copy them from the last `HXtra_*.log`).

- [ ] **Step 3: Unit run** (RAM load and file-7 writes only; HX Edit closed; preset 78 restored at the end):
  `bash study/scenario.sh --name panel_midi_1 "boot HXtra_panel_midi_1.hxf 1ee9f-1eeb3; ..."`. Steps:
  - Open the Mixer page 2 and turn Panel MIDI On (key steps).
  - Shots after each of: `cc 38 0`, `cc 38 127`, `cc 37 3`, `cc 37 0`, `cc 9 35`, `cc 9 0`, `cc 41 66`, `cc 9 5`, `cc 9 6`, `cc 9 3`.
  - After `cc 9 3`, a shot of the Save Preset screen, then `cc 9 35` to leave it. Never press Knob 3 there.
  - `cc 38 64` on channel 2: no change.
  - Panel MIDI back Off, then `cc 38 0`: no change.
  Expected: `shots/panel_midi_1/sheet.png` shows each change. Report which image is running at the end.

- [ ] **Step 4: Update the docs** with what ran and what was not checked. In particular, CC 9 = 42–51 need a preset with the Hold
  and FS6..FS10 functions set, which is not done unless the user sets one up.

- [ ] **Step 5: Commit** `git commit -m "Panel MIDI: built, emulator and unit results"` (push only when the user says).
