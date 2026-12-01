# Panel MIDI: MIDI driving the unit's physical controls (fork issue #2), a proposal

Status: **designed with the user, nothing built yet.** The user's direction (2026-12-01): take the Helix Stadium's MIDI map as the model and
match it where the HX Stomp can. The CC tables below come from Line 6's manuals and release notes, read on 2026-12-01 (links
per row group); they are documentation, not checked on a unit.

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
11. CC 9 = 0 goes to the Play view (as the Stadium's Home), whatever view is showing; VIEW itself is value 35.
12. CC 9 values from 35: 35 VIEW, 36 ACTION, 37–39 Knob 1–3 press, 40 Upper Knob press, 41 Lower Knob press, 42–46 hold
    FS1–FS5 (each does what its FS1–FS5 Hold setting picks, as a foot's hold), 47–51 press the virtual footswitches FS6–FS10
    (each runs its FS6–FS10 Function). Nothing existing moves: FS6–FS10 keep MIDI CC 20–24 and the Hold settings their values.
13. A mixer channel (3–6) that is also the MIDI Base Channel: the Base channel wins there (the stock global CCs and Panel
    MIDI); that output's mixer CCs go quiet.
14. MIDI Learn and the fixed maps never conflict: CC 9, 11–20 and 37–42 are never learnable, whether the maps are On or Off,
    as the stock keeps CC 0–3, 32 and 49–81 for itself.

## Build plan (next)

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

## Not verified

- Whether Stadium CC 38–45 and Helix CC 75–80 are absolute: the manuals say only "0–127".
- HX Stomp CC 71's exact behaviour on 3.80 and CC 74 (save).
- How CC 9's values 28–32 might be used by later Stadium firmware.
