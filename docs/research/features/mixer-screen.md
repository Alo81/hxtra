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

### After the first unit run (2026-11-29) [verified on unit, images HXtra_mixer_page_3/_4.hxf, screenshots]

- **Knob steps**: the stock step `0x28dfe6a8` (as `virtual_settings.s virt_turn`, a limits record built in `mp_step`) for
  every knob, so the mixer turns as a stock setting does. The Upper and Lower Knob send one count a detent (the stock view
  steps a section a count), so `mp_turn` multiplies theirs by 4: one detent, one dB [verified on unit: one Upper Knob count
  0dB -> -1dB].
- **The top half**: every drawn page's levels as a group of small vertical faders (the four sources, then the output's own
  level), 40 px a group, the shown page's lit (blue sources, white level), the others grey; L or R under each group and the
  pair's name over each two (Main, Send, Phones, In Blk), the shown one white. The title row holds the output (left) and its
  own level ("Level -1dB", right).
- **PAGE round**: PAGE> released on the last page goes to the first, PAGE< on the first to the last (`mp_release`: the page set,
  the press flags `[view+0x46/0x47]` cleared so the stock release does nothing, then the stock step's own repaint under the
  widget lock: `0x28dce854(view)`, `0x28dcf4d8(top view)`) [verified on unit].
- **Opening at Ins/Outs**: `mp_enter` chains the first call (`0x28dcf43a`, `bl 0x28dc5964`) of the panel handler's first-show
  path, with the view in r2. Left in the Mixer, the section becomes Ins/Outs (page 0) and the top view follows through
  `0x28dcf53c(top view, section)`, the Upper Knob's own section change [verified on unit].
- **Output Mixer On** is on the Mixer's first page only (io_mixer `MENU = False`); Ins/Outs ends with Path A Out again.
- **Long press**: FS6..FS10 Function **Mixer** (value 13, after GlobalEQ) writes the Mixer's category | 0x80 into the Global
  Settings view's section (`0x2812957c + 0xa`, the view the handlers take) and asks for view 3 and panel 9 (the panel handle
  table `0x28e2505c`); `mp_enter` opens the first drawn page for that mark. Not from the tuner or Global Settings itself.
  [verified on unit: FS8 Function = Mixer, FS3 held, Main L shown; FS8 put back to Stomp 8.]
- **MIDI**: the window is 38 CCs, the Input Mixer's levels last; a CC repaints Global Settings while it shows.

## MIDI Learn [verified on unit, 2026-12-01: the Mixer page's levels, CC and EXP: learn, use, reboot, forget]

The user's design (2026-11-30): hold a level's knob and send a CC; the assignments are global.

- **Learn:** on a drawn Mixer page, a knob's press (Knobs 1..3, the Lower and Upper Knob) puts its level's ID in `virt_held`
  (`src/m4/virtual_settings.s`) until any key's release. The press still does what it did (the reset, or 0 dB <-> Off at the default).
  The next MIDI CC that reaches `um_midi` while a level is held is bound to it, and its value is applied at once, so the level
  follows the controller straight away. One binding a press.
- **Use:** a learned CC sets its level exactly as the Mixer's CC window does (round(value × 73 / 127), one code to the DSP, the
  page repainted). A learned CC wins over the window. A level keeps one learned CC: learning it again moves it.
- **Forget:** ACTION held and the level's knob pressed lets its CC go (`ml_forget`), as the stock Edit view's "hold ACTION, press
  a knob" takes a parameter's controller off. That press does nothing else, and ACTION's release then opens no action panel.
- **Which CCs:** stock MIDI receive keeps CC 0..3, 32 and 49..81 for global functions, so those never reach `um_midi` and cannot be
  learned. Every other CC can, on any channel the unit listens on.
- **EXP 1 and EXP 2** are learned the same way: hold the level's knob and move the pedal. The pedals' listener (`0x28d947d0`,
  key-queue class 6: code 0 EXP 1, code 1 EXP 2, the position 0..1 as a float in the value word, registered at `0x28d96b5c`)
  ends in a tail call of the controller lookup at `0x28d947fe`; `um_exp` owns it. A learned pedal sets its level on every move,
  and the lookup still gets each move, so the pedal keeps whatever the preset assigns it (unlike a learned CC, which only drives
  its level). With the byte `0x281281e8` set the listener takes another branch, `0x28ddf6dc`, and never reaches
  `um_exp` [hypothesis: that byte is Controller Assign's own learn mode]. Forget is the same ACTION + knob press.
- **Every HXtra setting in Global Settings** (7e48932, 9aa2188) [verified on unit, 2026-12-01, `HXtra_glearn_2.hxf` (md5
  `e6481869…`, 9aa2188), RAM runs writing file 7's sectors only: Knob 3 held on Ins/Outs' Path A Out and CC 21 sent bound it;
  after a reboot, with nothing held, CC 21 = 127, 50 and 0 showed Main+Snd, Send/USB and Main L/R at once; ACTION + Knob 3 then
  let it go (CC 21 = 127 left Main L/R)]: a knob held down on
  any virtual setting in a stock-drawn section (Path A Out, Tap LED Color, the Input Mixer's levels and On, the long-press
  functions, Poly Idle, ...) arms Learn the same way: `virt_click` puts its ID in `virt_held`; ACTION held and the knob pressed
  lets its controllers go and does nothing else. Stock settings are not learnable. A learned level keeps its one-code path; any
  other setting goes through `virt_pos`, round(position × its max) (an Off/On: CC 64 and up is On), and when that changed,
  through `CHANGED` with a view no section matches (`ml_view`, +0xa = 0xff): the stock repaint returns at once and the features
  chained after it (`um_changed` for Path A Out and Output Mixer, `tap_changed`) hear it as a turn. Global Settings is repainted
  when it is showing: `um_page` keeps the panel each page paint passes, and while Global Settings shows `ml_apply` hands
  `CHANGED` that panel instead, so the stock repaints the slot. `HXtra_glearn_1` (7e48932) changed the setting but left the old
  value on screen: the dummy view skips the slot's widget update, and the full redraw alone does not refresh a stock section's
  value text (9aa2188 fixed it). `usb_monitor.py` fills the engine's `virt_forget` at build time (`Patch.cave_put`); builds without Learn
  assemble the engine as before (`VIRT_LEARN` 0; the pinned `test_sidechain_build` md5 holds).
- **Storage:** HXtra's store (Globals file 7, `tools/features/hxtra_store.py`), record tag 2: 130 bytes, one a source (CC
  0..127, then EXP 1 and EXP 2); each the learned setting's ID − 0xcb (0: none; the virtual IDs 0xcc..0x17d fit a byte). Before
  7e48932 a byte was a level's index + 1; only test units ever held such a record (this unit's is all zero after the tests). Read on the first CC after the store has loaded; written after the next settings
  save job when it changed. A stock boot never reads it.
- **On the unit** [verified on unit, 2026-12-01, `HXtra_learn_2.hxf` (md5 `959c8e1e…`, 54edc8c), RAM runs writing file 7's sectors only, the mixer Off, driven over USB input with `tools/unit/cc.py`]: on the Main L page, Knob 2 (A Right) held down and CC 20 = 127 sent set A Right to +12 dB; released, CC 20 = 64 set it to −24 dB (37 steps) and an unlearned CC 21 changed nothing. After a reboot, CC 20 = 127 set A Right to +12 dB with no learning. ACTION held and Knob 2 pressed: A Right kept +12 dB, no action panel opened, and CC 20 = 0 no longer moved it; after another reboot CC 20 still did nothing.
- **A bug it found:** `HXtra_learn_1` came up without HXtra's USB commands (mirror and input refused, error -45, "no handler"). The Learn block emptied `usb_monitor.s`'s last literal pool, so `um_ctx` fell on an unaligned address, and `um_levels`' `stmia` there faults on the M4 (unicorn does not trap it). Fixed by aligning the words (54edc8c); `test_the_words_stm_and_ldm_take_are_aligned`.
- **EXP on the unit** [verified on unit, 2026-12-01, `HXtra_exp_1.hxf` (md5 `8a815b80…`, 787f0e5), RAM runs writing file 7's
  sectors only; the pedal moves injected over USB input as class 6 events (`tools/unit/exp.py`), no pedal plugged in]:
  on the Main L page, EXP 2 moved to 0.3 and 1.0 changed nothing; Knob 3 (B Left) held and EXP 2 at 1.0 set B Left to +12 dB;
  released, 0.8 then 0.5 left it at −24 dB. After a reboot EXP 2 at 1.0 set +12 dB with no learning; ACTION + Knob 3 then let it
  go (EXP 2 at 0.0 left +12 dB). [verified offline: emulated, `test_a_held_level_takes_an_exp_pedal_and_the_stock_still_gets_every_move`]
  the stock lookup still gets every move with the same arguments. Not checked on the unit: a real pedal (its driver queuing the
  same class 6 events), and a preset's own EXP assignment still following a learned pedal.
- **Forget All** [verified on unit, 2026-12-01, `HXtra_forget_3.hxf` (md5 `69f50e55…`), file 7 writes to the card, the rest in
  SDRAM]: the Mixer section's second page (stock-drawn; the drawn pages start at the third, `mixer_page.FIRST` 2) holds
  "MIDI Learn: Forget" (`mixer_page.learn_clear`, virtual ID 0x110, one value). Its knob press opens the stock confirmation
  dialog, "Forget MIDI Learn?", Knob 1 Cancel, Knob 3 OK; OK lets every CC and pedal go. On the unit: CC 23 learned on Main L's
  A Right (100 → −4 dB); the dialog stayed up until answered; Cancel came back to the same page and CC 23 still worked (80 →
  −15 dB); OK came back to it too and CC 23 at 127 then changed nothing, also after a reboot.
  - How: the press reaches `um_changed` (a one-value setting's only `CHANGED` comes from a press: a turn cannot change it, and
    Learn's own path sends only changes), and `ml_dlg_open` ends the press's Learn hold, sets the dialog's kind to 5 and enters
    the stock "Clear custom name?" opener (`0x28d96754`) past its own store of kind 3, which asks the UI task for the dialog
    view (request bit `0x800`). See [m4/confirm-dialog.md](../m4/confirm-dialog.md) for the dialog. `ml_dlg_paint` owns the
    paint's call of the close for a kind it does not know (`0x28dcc6ee`): kind 5 gets its text in the paint's string and no
    countdown (the stock kinds but 3 close themselves after 300 ticks: a few seconds on the unit). `ml_dlg_ok` owns the OK's call at
    `0x28dcc4f2`: kind 5 zeroes the table and stores it, and the OK goes on to close the dialog.
  - Back from the dialog the Global Settings view runs its first-show setup again, where `mp_enter` would send a Global
    Settings left in the Mixer to Ins/Outs (`HXtra_forget_1` did): it now keeps the page when the dialog's kind is 5, and sets
    the kind to 0xff, so the next Global Settings opens as before. A mark in the section byte did not work
    (`HXtra_forget_2`): the press's own page repaint reads that byte first.
- **Not built:** feedback on screen when a CC or pedal is learned or forgotten, Learn for stock settings.
