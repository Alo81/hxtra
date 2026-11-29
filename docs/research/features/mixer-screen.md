# Mixer screen: research and plan

A screen of the mixer's own: one output (or Input Mixer side) a page, its four sources side by side on Knobs 1..3 and the Lower
Knob, instead of the Global Settings sections' three settings a page. Status tags as in [conventions.md](../conventions.md).
The settings, their storage, MIDI and the knob press's toggle stay as they are ([io-mixer.md](io-mixer.md)); the screen is a
new front end to them.

## What the stock UI gives [verified offline, disassembly of the stock 3.80 Entry 0]

- **Global Settings' events** (`0x28dcf140(event, view)`, turns): while the view's mode `[view+0x44]` is 0, knob index
  `[event+1]` 0..2 calls the slot turn `0x28dcef50(view, slot, delta)`, 3 (the Upper Knob) steps the section
  (`[view+0xa]`, wrapping 0..last, then the section paint `0x28dce854`), and **4 (the Lower Knob) falls through: the stock view
  ignores it**. So the Lower Knob is free for a fourth control on a mixer page. Keys: `0x28dcf1ac` (class 1 a table on codes
  0..8; class 2 the codes 6, 7, 8: ACTION, PAGE◀, PAGE▶).
- **The bottom half's three columns are one fixed set of widgets** shared by the list A views (the Edit view's parameters,
  Global Settings' slots): label text widgets (0x30 bytes, `0x281f76a8 + 0x30 * slot`, set through `0x28dc654c..`), slider
  widgets (0x5c bytes, `0x281f77b0 + 0x5c * slot`, set through `0x28dc648c..`) and more text at `0x281f7370..`; every setter
  checks `slot <= 2`. The shared paint `0x28dc566c(fb, fb)` takes the widget lock (`0x28e24970`), erases every one of them,
  then draws them (text `0x28e24c30`, the sliders `0x28e24a78`/`0x28e24aa0`, rectangles `0x28e24b58`, images `0x28e24a00`).
- So a fourth column is new widgets of HXtra's own, painted by a chain on that paint while a mixer page shows, and the stock
  three moved to a four-column layout there (and back on leaving). Widget types, fonts, anchors and the erase/draw passes:
  [m4/home-screen.md](../m4/home-screen.md), [m4/text-and-fonts.md](../m4/text-and-fonts.md).
- **Checking it on the unit**: a dev build with `HX_SCREEN_MIRROR` and `HX_USB_INPUT` lets `tools/hx_mirror.py shot` take the
  screen and `tools/hx_input.py` turn the knobs from the computer (each load still needs the user's go).

## The plan [hypothesis: not built]

1. Find the slider widget's constructor and the three columns' positions (who sets `0x281f76a8..` and `0x281f77b0..`), and
   the Global Settings paint's path to `0x28dc566c`.
2. The mixer as Global Settings sections with a layout of their own (hosted in the stock view, so VIEW, the Upper Knob's
   section step, PAGE◀/PAGE▶ and the save behave as stock): pages Main L, Main R, Send L, Send R, Phones L, Phones R, then
   Input L, Input R; on each, A Left, A Right, B Left, B Right (Main L, Main R, Return L, Return R for the inputs), the page's
   output as its title. Knobs 1..3 the first three, the Lower Knob the fourth; each knob's press the reset / 0 dB-Off toggle.
   MIDI CCs, Mixer On and Input Mixer On on a last page.
3. A shortcut that opens Global Settings at the mixer (the view-switch requests of [m4/home-screen.md](../m4/home-screen.md),
   as long press opens Global EQ).

A view of its own (an eleventh view ID) was weighed against hosting: the view table `0x28e25098` has ten fixed entries and the
UI task's switching, VIEW's way home and the save worker all know them, so hosting in Global Settings costs much less.

**Risks**: painting on the UI thread under the widget lock (the GR meter's freeze came from a setter off it,
[gr-meter-log.md](gr-meter-log.md)); code room for the new widgets; text widths (four columns of 80 px: "−60 dB" in
`hx21_regularFont` fits).

## What is built [verified offline: emulated (tests/test_mixer_page.py) and built on the stock Entry 0; not yet on the unit]

`tools/features/mixer_page.py` (with HX_IO_MIX) makes one Global Settings section, **Mixer**, by `PAGES`: page 1 holds the
stock-drawn switches (Mixer Output, Mixer Input, MIDI CCs), pages 2..9 are empty slots that `src/m4/mixer_page.s` draws itself:
Main L, Main R, Send L, Send R, Phones L, Phones R, In Block L, In Block R. The Output and Input Mixer features keep their
settings, IDs, storage and MIDI, with `MENU = False` (no sections of their own).

- **Knobs** (on a drawn page, the view's mode `[view+0x44]` 0): Knobs 1..3 and the Lower Knob (knob code 4) the four sources
  (A Left, A Right, B Left, B Right; Input L, Input R, Return L, Return R on the In Block pages), the Upper Knob (code 3) the
  output's own level (none on the In Block pages). 4 encoder counts a step, each column's counts its own, dropped on a new
  page. A press (key type 1, codes 0..4) sets the default, or at the default the press value (0 dB <-> Off).
- **Taking an event from the stock handler**: a chain's before handler cannot skip the original, so `mp_turn` / `mp_key`
  change the event's code to one the stock handler ignores (knob 9; key code 3, which the press table sends to its return)
  and `mp_done`, the after handler, puts it back. PAGE◀/PAGE▶, ACTION and VIEW stay stock.
- **Storing**: `hxtra_setting_set`, then `0x28dceb30(view, ID)` as a slot's change would be (its chain sends the level to the
  DSP: src/m4/usb_monitor.s `um_changed`), then the redraw request `(0, 1)`.
- **Drawing**: after the top view's paint `0x28dcf5a8(fb, view)` (title and strip) and after the list views' bottom paint
  `0x28dc566c(fb, fb)`, while Global Settings (view 3) is current and a drawn page shows: the whole screen black, then the
  page's title, each column's label, value (`Off`, `-60 dB` .. `+12 dB`) and a bar as wide as the level is high, the output's
  level larger at the top. Straight into the framebuffer (FILL, TEXT), as `more_snapshots.s` draws its camera.
- **Leaving a drawn page** (the section paint `0x28dce854` with no drawn page, after one): as on coming back from Global EQ
  (the panel handler `0x28dcf40c` and the top view's `0x28dcf600`): the next framebuffer cleared (`0x28db8554`), the top view's
  texts (`view+8`, `+0x60`, `+0x90`: `0x28e24be0` → ROM `0x1000200c`, the node marked dirty when visible) and its six strip
  icons (`0x28e24c80` → ROM `0x10001c14`) marked to be drawn again, and the redraw `(1, 1)`. ROM `0x10003468(node)` is the
  mark: `node[0x20] = 0`, `node[0x24] = 1` [verified offline].

To check on the unit: the press codes 3 and 4 as the Upper and Lower Knob's (as the turns' knob codes,
[usb-input.md](usb-input.md)); that the paint order leaves nothing of the stock screen on a drawn page; that leaving one brings
back the bottom half too; the layout and fonts (screenshots with HX_SCREEN_MIRROR).
