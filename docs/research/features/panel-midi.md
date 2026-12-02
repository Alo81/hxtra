# Panel MIDI: MIDI driving the unit's physical controls (fork issue #2), a proposal

Status: **built (2026-12-01), tested on the emulators and on the unit (see Tests and On the unit below).** The user's direction (2026-12-01): take the Helix Stadium's MIDI map as the model and
match it where the HX Stomp can. The CC tables below come from Line 6's manuals and release notes, read on 2026-12-01 (links
per row group); the tables are documentation; what ran on the unit is under "On the unit".

## What the HX Stomp already takes (stock 3.80, Global MIDI channel)

From the HX Stomp Owner's Manual for firmware 3.80 (40-00-0408 Rev D,
<https://cf3.zzounds.com/media/Line_6_HX_Stomp_Owners_Manual-21bc0c505f3e387877e699d233de93f8.pdf>) and the 3.10/3.15 release
notes (<https://kb.line6.com/helix-3-10-3-11-release-notes>, <https://kb.line6.com/helix-3-15-release-notes>):

| CC | Function |
| --- | --- |
| 1, 2 | EXP 1, EXP 2 |
| 49–53 | FS1–FS5 (since 3.10 momentary: 64–127 press, 0–63 release) |
| 60–63, 65, 66 | Looper: overdub/record, stop/play, play once, undo, forward/reverse, full/half speed |
| 64 | Tap tempo |
| 68 | Tuner on/off |
| 69 | Snapshot 1–4 (0–3), 8 next, 9 previous |
| 70 | All Bypass |
| 71 | "Engages the MODE switch" (older manuals: 0–5 picks a footswitch mode) |
| 72 | Previous / next preset (0–63 / 64–127) |
| 73 | Play/Edit view toggle |
| 74 | Reserved in the manual; the 3.15 notes say it saves the preset [hypothesis: untested] |
| 75–77 | Knobs 1–3, 0–127 |
| 81 | PAGE: 0–63 left, 64–127 right |

This matches the firmware: MIDI receive (`0x28d9b89c`) keeps CC 0..3, 32 and 49..81 for itself [verified offline] and passes
every other CC to the controller lookup, where HXtra's `um_midi` sees it first ([io-mixer.md](io-mixer.md)).

**Not reachable by MIDI on a stock HX Stomp:** a knob *press* (Knobs 1–3, Upper, Lower), the Upper and Lower Knobs' turns,
VIEW, ACTION, HOME, the action panel, Global Settings, a footswitch *hold*. No Line 6 unit documents MIDI for knob presses or
relative encoder turns (Helix, HX Stomp, POD Go 2.0, Stadium).

## The Helix Stadium's map (manual v1.4)

<https://manuals.line6.com/en/helix-stadium/live/midi.md>. Global channel (1 by default):

| CC | Function |
| --- | --- |
| 1, 2 | EXP 1, EXP 2 |
| 7, 8 | XY controller X, Y |
| 9 | A top-panel button, More Mode switch or onscreen icon, by value: 0 Home View, 1 Song View, 2 Amp, 3 Save, 4 XY, 5 <PAGE, 6 PAGE>, 7–9 Matrix panels, 10 Undo, 11 Redo, 12 Preset Down, 13 Preset Up, 14 Preset List, 15 Preset Info, 16–19 Info scroll/zoom, 20 Preset Clip, 21–22 Stopwatch, 23 Click, 24 Mute All, 25 Focus, 26 Song List, 27 Flag List, 28–32 none, 33 Song Settings, 34 Tuner |
| 32 | Setlist select (then a PC picks the preset) |
| 36 | Toe switch (any value toggles) |
| 37 | Footswitch mode: 0 Stomp A, 1 Stomp B, 2 Preset, 3 Snapshot, 4 Combo, 5 Unassigned, 6 Transport |
| 38–45 | Knobs 1–8, 0–127 |
| 46–51 | Song transport (cue marker, return to zero, cycle, song, marker, play/pause) |
| 52–55, 58–60, 62 | Looper (moved from 60–67 on Helix) |
| 63 | Playlist |
| 64 | Tap tempo |
| 69 | Snapshot 1–8, 8 next, 9 previous |

Gone on the Stadium: footswitch emulation (CC 49–59 are transport now), CC 68 tuner (CC 9 = 34), CC 72 preset up/down (CC 9 =
12/13). Its Matrix Mixer listens on three channels of its own (3, 4, 5: 1/4", XLR, Phones): Level CC 11–29, Pan 34–52, Mute
57–75, Solo 80–98, Clear Solo 103 (1.4 release notes, <https://kb.line6.com/helix-stadium-1-4-release-notes>). Its Command
Center only sends; there is no page that maps incoming MIDI to hardware.

## Proposal: the Stadium's CCs that are free on the HX Stomp

The Stadium's CC 9, 36, 37 and 38–45 all fall outside the HX Stomp's kept range, so `um_midi` can take them with no stock
behaviour lost. Behind one HXtra setting, **Panel MIDI Off/On** (default Off, so a rig that already uses those CCs is safe), on
the Global channel:

| CC | HXtra on the HX Stomp | How |
| --- | --- | --- |
| 9 | The Stadium's values where the HX Stomp has the control: 0 Home, 3 Save, 5 <PAGE, 6 PAGE>, 12 Preset Down, 13 Preset Up, 14 Preset List, 34 Tuner. Values past 34 for what only the HX Stomp has: VIEW, ACTION, HOME, Knob 1–3/Upper/Lower press. | Key-queue events, as USB input sends them ([usb-input.md](usb-input.md)) |
| 37 | Footswitch mode: 0 Stomp, 2 Preset, 3 Snapshot as the Stadium; 1 (Stomp B) → Scroll? | The MODE switch's own call |
| 38–42 | Knobs 1–3, Upper, Lower, absolute 0–127 | 38–40 as stock CC 75–77 do; Upper/Lower as their parameter's range |

Not mapped: CC 7/8 (no XY on the HX Stomp), 36 (the HX Stomp has no toe switch input; its EXP jack takes a second pedal or
FS4/FS5), 43–45 (no knobs 6–8).

**The user's answers (2026-12-01):**
1. The HX Stomp-only buttons (VIEW, ACTION, knob presses) are CC 9 values 35 and up.
2. CC 41/42 drive the Upper and Lower Knobs, absolute, after CC 38–40 for Knobs 1–3.
3. CC 37 = 1 (Stomp B) picks Scroll mode.
4. The Mixer gets a Stadium-style fixed CC map (per-channel, levels only) as an option beside MIDI Learn.
5. Footswitch holds by MIDI: yes, as CC 9 values after the HX Stomp's buttons (hold FS1..FS5 fires its long-press function).
6. Panel MIDI listens on the MIDI Base channel only, as the stock global CCs.
7. CC 41/42 (Upper, Lower) are **relative** turns: 65–127 that many clicks clockwise, 0–63 counter-clockwise, 64 nothing (the
   Upper Knob mostly selects). CC 38–40 (Knobs 1–3) stay absolute.
8. The mixer map: a channel per output, fixed: 3 Main, 4 Send, 5 Phones, 6 In Block. On each, CC 11/12 the output's own L/R
   level, CC 13–16 A L, A R, B L, B R into L, CC 17–20 the same into R (In Block: Input L/R, Return L/R). It replaces the old
   CC windows (82–119, 90–127): the MIDI CCs setting becomes Off / Stadium map.
9. MIDI Learn: a "forget all" entry in the Mixer section, a press opening a confirmation dialog (the stock alert view, view 7,
   to research); a brief on-screen message when a CC or pedal is learned or forgotten; stock settings not learnable for now.

**More answers (2026-12-01, later):**
10. The Panel MIDI On/Off setting goes on the Mixer section's second page, beside "MIDI Learn: Forget".
11. CC 9 = 0 goes to the Play view (as the Stadium's Home), whatever view is showing; VIEW itself is value 35. The Play view is
    firmware view 0 (gPlayViewID: the big preset name over the footswitch strips, where PAGE steps the footswitch mode); view 1
    is Edit (the signal flow). CC 9 = 14 Preset List acts on the Play view only: there the Upper Knob's press opens the list
    (view 8, snapshot emulator), on the Edit view it acts on the selected block (controls.md).
12. CC 9 values from 35: 35 VIEW, 36 ACTION, 37–39 Knob 1–3 press, 40 Upper Knob press, 41 Lower Knob press, 42–46 hold
    FS1–FS5 (each does what its FS1–FS5 Hold setting picks, as a foot's hold), 47–51 press the virtual footswitches FS6–FS10
    (each runs its FS6–FS10 Function). Nothing existing moves: FS6–FS10 keep MIDI CC 20–24 and the Hold settings their values.
13. A mixer channel (3–6) that is also the MIDI Base Channel: the Base channel wins there (the stock global CCs and Panel
    MIDI); that output's mixer CCs go quiet.
14. MIDI Learn and the fixed maps never conflict: CC 9, 11–20 and 37–42 are never learnable, whether the maps are On or Off,
    as the stock keeps CC 0–3, 32 and 49–81 for itself.

## Firmware findings (2026-12-01, offline: Ghidra decompile and disassembly of 3.80)

- **Where the channel is read.** Two receivers, `0x28d9b934` (port 0) and `0x28d9baf8` (port 1; they differ only in the
  port number they pass on), handle a CC (`msg[4] == 3`) by reading the Base Channel, `GET_VALUE(9)` (`bl 0x28e1f844` at
  `0x28d9ba3e` and `0x28d9bc02`, out buffer `sp+0x14`, value at `sp+0x18`). Then they compare it with the message's channel
  byte `msg[0xc]` (0-based; 16 = Omni, which takes channels 0..14 only while the byte at `[0x28d9baec]` is set). On a match
  they call MIDI receive `0x28d9b89c(msg + 4)`. Anything else is dropped, so `um_midi` only ever sees Base-channel CCs.
  r4 holds `msg` at both calls: `msg[0xc]` channel, `msg[0xd]` CC, `msg[0xe]` value.
  - **For the mixer map (channels 3..6):** wrap those two `GET_VALUE(9)` calls. The wrapper calls `GET_VALUE`, then, for a
    CC on a mixer channel other than the Base Channel, applies the mixer CC. The stock code then drops it as before.
    It runs under the receivers' lock `0x281ccb74`, as `um_midi` already does.
  - **Omni (the user, 2026-12-01):** with the Base Channel at Omni every channel is the Base Channel, which would quiet the
    mixer map under decision 13; instead the mixer map stays on for channels 3..6 under Omni (CC 11..20 have no stock use).
- **MIDI receive** `0x28d9b89c`: CC 4..31, 33..48 and 82..127 go to the controller lookup `0x28dde408` (owned by `um_midi`
  at `0x28d9b91a`), unless the byte at `ctx + 0x24b8` is set (stock Controller Assign learn: `0x28ddf6dc`). The rest go to
  `0x28d9b120(cc, value)`, or, while learning, to `0x28dc5ce4("This CC# is reserved!", 2000)`.
- **The stock global-CC switch** `0x28d9b120(cc, value)` is callable from `um_midi` for Panel MIDI (same task, same lock):
  - CC 75..77 (case 0x4b..0x4d): Knobs 1..3, absolute, through the shown page's parameter. CC 38..40 = `0x28d9b120(75 + n, v)`.
  - CC 71 (0x47): Footswitch Mode, setting 21 (0x15). Values 0..3 set it directly, 4 next, 5 previous. CC 37 = `0x28d9b120(71, v)`:
    the setting's order is 0 Stomp, 1 Scroll, 2 Preset, 3 Snapshot [verified on unit, run `panel_midi_1`, see On the unit; offline, 2026-12-01: the stock value is stored as
    sent (snapshot emulator); the Play view's PAGE handler `0x28dc8618` steps it down / up over 0..3 with a wrap, as the unit
    steps the four modes; the footswitch handler `0x28dd1978` holds a press back for a two-switch bank step only at 2 and 3
    (`mode - 2 < 2`), and at 3 its FS1+FS2 sets 2: the bank modes are 2 and 3, Preset then Snapshot]. No CC 37 map is needed.
  - CC 72 (0x48): preset down below 64, up from 64 (CC 9 = 12/13). CC 68 (0x44): tuner toggle (CC 9 = 34). CC 81 (0x51): PAGE
    (CC 9 = 5/6, value as stock). CC 73 (0x49): Play/Edit view `0x28d962d0`.
  - CC 74 (0x4a): `0x28df024c` then `0x28df0430` [hypothesis: the save the 3.15 notes describe]. Testing CC 9 = 3 Save on the
    unit writes to the card, so it needs the user's yes, or a test preset at 42C backwards.
- **The on-screen message** (build item 3): `0x28dc5ce4(text, ms)` is the stock popup, e.g. "This CC# is reserved!" for 2000 ms.

## Build plan (done: Tasks 1-6 of the Panel MIDI plan; the list is kept as the design record)

1. **Panel MIDI** (`um_midi`, `src/m4/usb_monitor.s`; the setting in `mixer_page.SETTINGS`, page 2 slot 2):
   - Learn refuses CC 9, 11–20, 37–42 (`ml_cc` binds nothing for them, and a learned byte there is ignored).
   - Base channel only: find where MIDI receive keeps the channel and the Base Channel setting.
   - CC 9: key-queue events as USB input sends them ([usb-input.md](usb-input.md)): presses, holds (type 5 after 1 s, as
     `hx_input.py hold`), knob presses; Play view by the view request (research: which request bit or call shows it);
     the Stadium's values the HX Stomp has (3 Save, 5/6 PAGE, 12/13 Preset Down/Up, 14 Preset List, 34 Tuner) by their
     stock paths (research each; stock CC 72/68 and PAGE CC 81 already do some of them). FS6–FS10 by `long_press.s`'s
     virtual footswitch press.
   - CC 37: footswitch mode 0 Stomp, 1 Scroll, 2 Preset, 3 Snapshot (research the MODE switch's call; stock CC 71).
   - CC 38–40: Knobs 1–3 absolute, as stock CC 75–77 (find their handler and call it). CC 41/42: Upper/Lower relative turns
     (65–127 clockwise clicks, 0–63 anticlockwise, 64 none) as knob events in the key queue.
   - Emulator tests, then a RAM test on the unit with screenshots.
2. **Stadium-style mixer map:** Output Mixer > MIDI CCs becomes Off / Stadium map (the 82–119 and 90–127 windows go);
   channels 3 Main, 4 Send, 5 Phones, 6 In Block; CC 11/12 the output's L/R level, 13–16 A L, A R, B L, B R into L, 17–20
   into R (In Block: Input L/R, Return L/R); 0–127 across a level's range as the window did; quiet on the Base channel.
3. **On-screen message** when a CC or pedal is learned or forgotten (research the stock's popup drawing).
4. Later: the fork's block knobs under stock Controller Assign; a real EXP pedal test.

## Tests

Full suite once on `ddr2-bench` 6b92f06, `pytest -q -n auto -p no:cacheprovider`: 2849 passed, 82 skipped (the skips are the
upstream NAM tests, `-m nam`, and macOS-only picture tests) in 135 s. Emulator tests: `tests/test_snapshot_panel_midi.py` (the
receive path end to end on the snapshot emulator), the stub tests in `tests/test_usb_monitor.py` and `tests/test_usbmon.py`.

## On the unit [verified on unit, 2026-12-01]

Image `HXtra_panel_midi_1.hxf` (built from 6b92f06 with `HX_NAM_SLOTS=0 HX_WATCHDOG=1 bash build_img2.sh`, md5
`3c85d4008fffac0cb087e297bc982829`), RAM-loaded with file 7 writes only (`--writes 1ee9f-1eeb3`), driven by
`tools/unit/scenario.py`; runs `panel_midi_1` (main scenario, `study/panel_midi_1.txt`) and `panel_midi_1b` (rest,
`study/panel_midi_1b.txt`); screenshots stay local (`shots/`). The unit booted on the Edit view of preset 27A "New Preset".

- Setting: Mixer page 2 slot 2 shows "MIDI Panel Off". It turned On with Knob 2 turned +10 and back Off with -10. One to
  three clicks changed nothing on the unit (the mixer's step is scaled; the Upper/Lower Knob multiply theirs by 4, Knob 2
  on this page evidently needs more than 3 clicks to cross Off/On): `turn knob2 10` is the scenario's step.
- With Panel MIDI On: CC 9 = 35 (VIEW) on Global Settings went to the Edit view; CC 9 = 0 went to the Play view (big preset
  name over the footswitch strips); CC 9 = 35 on the Play view went back to the Edit view.
- CC 37 on the Play view: 1 shows the PRESET down/up arrow strips (Scroll), 2 shows the bank names 27A 27B 27C (Preset), 3
  shows the snapshot icons 1 2 3 (Snapshot), 0 the plain stomp strips: the order 0 Stomp, 1 Scroll, 2 Preset, 3 Snapshot
  holds on the unit (Scroll read from its arrow strips, Stomp from the plain empty strips).
- CC 9 = 14 on the Play view opened the Preset List (26B, 26C, 27A, 27B; Reorder Preset, Snapshot); CC 9 = 0 left it.
  CC 9 = 14 on the Edit view changed nothing.
- CC 41 = 66 on the Edit view moved the cursor two blocks along the signal path (to an empty slot, "None"); CC 41 = 62 moved it
  back two. CC 9 = 5 and 6 showed no change there (the empty slot has no pages): not a useful check.
- CC 9 = 3 opened the Save Preset screen (Cancel / Character / Save); CC 9 = 35 left it, nothing was saved (Save never pressed;
  the preset kept its name).
- CC 38 = 0 and 127 on the Edit view's Input block set Knob 1 (Gate) Off and On. On Global Settings / Mixer pages CC 38 changes
  nothing (guess: stock CC 75 acts on the shown block page's parameter and a mixer page has none; not checked in the code).
- CC 38 = 0 on channel 2 (Base Channel 1): Gate stayed On. Panel MIDI Off, CC 38 = 0 on the Edit view: Gate stayed On.
- Footswitch Mode was left at 0 (Stomp). Panel MIDI was left Off (file 7).

**Not checked on the unit:** CC 9 = 42-51 (Hold FS1-FS5 and Press FS6-FS10: need a preset with the Hold and FS6..FS10 functions
set, not set up); CC 9 = 12/13 (preset change), 34 (Tuner), 36 (ACTION), 37-41 (knob presses), 40/41 on other pages; CC 39/40
and CC 42; CC 9 = 5/6 on a block with pages; a flood of CC 41; Panel MIDI On with Controller Assign rigs. Gate was toggled in
27A's edit buffer and put back (the screen shows the preset's modified mark); preset 78 was never loaded.

## Found after the unit check (final review, 2026-12-01)

- **Mixer-page deadlock, fixed (0eef699, 4a12e3b on `ddr2-bench`).** On `panel_midi_1` PAGE< from Main L to page 2 froze the
  screen and the watchdog reset the unit to stock: the stock page's frame clear ran under the widget lock, the reverse of the UI
  loop's paint-lock then widget-lock order. The restore now runs after the handler (`mp_done`). The pushed `io-mixer-page`
  branch still has the deadlock: the fix is only on `ddr2-bench`. Details: `.superpowers/sdd/2026-12-01-panel-midi/debug-stock-fallback.md`,
  `tests/test_snapshot_mixer_lock.py`.
- **CC 9 = 3 on the Save screen would save, so it does nothing there.** The stock key listener `0x28d95b94` takes the VIEW +
  ACTION chord on view 4 (Save Preset) as the quick save (`0x28df0470` with the preset's name) [verified offline: decompile; in the
  snapshot emulator before the guard]. `pm_save` takes CC 9 = 3 and puts nothing while `CURRENT_VIEW` is 4. In every other
  view the chord only opens the Save screen (the listener's other chord paths, ACTION with PAGE keys, are not ours); no other
  view makes the chord do more. Tests: `test_cc9_3_does_nothing_on_the_save_screen`,
  `test_cc9_3_opens_the_save_screen_and_a_second_one_does_not_save`.
- **On the unit with the fixed code** [verified on unit, 2026-12-01]: image `HXtra_panel_midi_3.hxf` (built from e0496bf, md5
  `c9388375b5a6d026e42ec1a7d27f6a67`), run `panel_midi_3` (`study/panel_midi_3.txt`, 22 shots): Main L drawn, PAGE< to page 2
  (stock page whole, no freeze), PAGE> / PAGE< round trips, VIEW out of a drawn page (the Edit view), CC 38 = 0 / 127 (Gate Off /
  On), CC 9 = 35 / 0 / 14 and back, CC 37 = 1 then 0, CC 9 = 3 once (the Save screen), CC 9 = 35 out of it, Panel MIDI Off again.
  No freeze, USB answered throughout. Not sent on the unit (by ruling): a second CC 9 = 3, 39 or any Knob 3 press on the Save
  screen; the snapshot test covers the guard. On a drawn page the Upper Knob sets the page's output level (it does not change the
  section: `mp_turn` takes it); after a +1 the first -1 click did not lower the level (a lost count, not investigated).
- **For controller setups:** send each action once. CC 9 = 0 means the Play view, so a momentary button that sends 3 on press and 0
  on release opens Save and jumps back to Play.
- **Save guards (two more, after the re-review).** (1) The view guard reads `CURRENT_VIEW` when the CC arrives, but the stock listener
  checks view 4 when the chord is delivered: two CC 9 = 3 sent before the UI has switched would still quick-save (the second chord
  is delivered after the view became 4; `pm_busy` only drops it while the first group is still queued). So after a CC 9 = 3 that
  queued the chord, further CC 9 = 3 are ignored for 3 s (300000 ticks; the Save screen shows about 1 s after the CC, so 1 s was marginal), the last-sent tick kept in the module's data (`pm_data`),
  compared unsigned (tick wrap safe); a chord dropped for lack of room starts no lockout. **Tick source** [verified offline,
  Ghidra]: `0x28dadb9c` returns the 32-bit tick count (the word `0x10081008`), 10 us a tick: the ROM sleep `0x10000830` turns
  (us + 9) / 10 into ticks added to that word (a 1000 us LED-task sleep is 100 ticks), `0x28dadba8` returns the 64-bit
  value x 10 (us), and the LED task `0x28da3168` tests `(ticks now - ticks before) * 10 > 499999` and passes `* 10 / 1000` ms to
  `0x28da2a94`. It wraps after about 11.9 hours; a 3 s window is clear of that. The emulators stub it (the snapshot's word stands still).
  (2) CC 9 = 39 (Knob 3 press) does nothing while `CURRENT_VIEW` is 4: that press is the Save screen's Save button (the
  Save view's key handler `0x28dcaddc`, key code 2 in its Save kind, calls `0x28df0470`). Other knob presses are unchanged on view 4.
  Other writers of that save (`0x28df0470`): only `0x28dcaddc`, `0x28d95b94` (the chord) and `0x28e1bdb4` (a host message
  from HX Edit, not a key); no other view's key handler reaches it. MIDI never writes the card now. Tests:
  `test_a_second_cc9_3_within_the_window_queues_nothing` and its window, wrap and 39 siblings in `tests/test_panel_midi.py`,
  `test_two_cc9_3_before_the_ui_runs_never_save` (the race) in `tests/test_snapshot_panel_midi.py`.

## Not verified

- Whether Stadium CC 38–45 and Helix CC 75–80 are absolute: the manuals say only "0–127".
- CC 74 (stock save): not run; CC 9 = 3 opens the Save screen only.
- How CC 9's values 28–32 might be used by later Stadium firmware.
