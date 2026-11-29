# Open issues: design and implementation plans (2026-11-29)

A plan for each open issue on wisemandenny/hxtra as of 2026-11-29, written for review before any of it is built. Each plan gives the goal, what the repo already knows (with links), a design, the steps, the risks, and a rough size (S: a day or less, M: a few days, L: a week or more, R: research first). Status tags as in [conventions.md](conventions.md); everything here is a plan, so a design is a hypothesis until built.

Several I/O issues are parts of one design, the I/O mixer ([features/io-mixer.md](features/io-mixer.md)). They come first, and each says which part of the mixer covers it.

## The I/O group (the I/O mixer covers most of it)

The mixer's pieces and where each stands:

| Piece | Status |
|---|---|
| (a) Output Mixer | DSP built, ssim-tested |
| (b) Input Mixer's jack readers | designed |
| (c) a Mixer block for per-preset levels | Option B, proposed |
| (d) sources beyond buses A and B: the dry inputs, Main before Global EQ, the Phones block's bus | not designed |

### #227 Path A Out Main+Snd: no audio on the Send (bug) — R, then S

- **Report:** v1.2.1, run from RAM, built on the setup page with every DSP feature and "3" NAM slots. Main+Snd gives nothing on the Send jacks.
- **Known:**
  - Main+Snd has been verified on the unit (post-send-9, [features/usb-monitor.md](features/usb-monitor.md)).
  - Every DSP feature does not fit beside 3 NAM slots (512 words; `tools/block3.py`), so the build was probably 2 slots, or a different set.
  - [hypothesis] One way to get exactly this symptom: an image whose M4 side sends Main+Snd but whose DSP side lacks `main_send.asm` (e.g. a cache from another set of options). Path A stays on Main, and nothing adds it into the Send.
- **Steps:**
  1. Ask the reporter for the image's MD5 and `HXtra-options.txt`, or the exact page selection, and whether Output B or a Send block is in the preset.
  2. Rebuild that set and check that the DSP image holds `main_send.asm` (`[+] Entry 2: ... USB monitor` lines).
  3. Check the cache (`m4cache.json`) for the selection's DSP/M4 pairing.
  4. If the image is right, retest on the unit with PR #228's branch.
- **Note:** the reporter is this repo's owner's account, so the details can be had directly.

### #226 Volume doesn't control the Send with Path A Out on Send/USB (bug) — done in PR #228

- PR #228 (`usb-monitor-send-volume`) puts the knob on the Send jacks in Send/USB and Main+Snd [verified on unit 2026-11-28]. That covers both parts of the report, including "all 4 simultaneously" in Main+Snd.
- **Step:** close with #228's merge.
- With the Output Mixer the knob turns every jack (`io-mixer.md`, "The Volume knob turns every jack").

### #207 Isolate Aux In from Main L/R (IEM) — M, after (b)

- **Goal:** with the Return jacks as Aux In (`returnType` = 1, Global Settings > Ins/Outs), the aux signal goes to the phones only, with its own level. The instrument stays on Main.
- **Known:**
  - `returnType` is app parameter slot 54 ([sharc/usb-routing.md](sharc/usb-routing.md)). [hypothesis] Blob 1 sums the aux input into the output bus before the writers, so the Output Mixer can't take it back out of bus A.
- **Design:**
  - The Input Mixer's reader (`0x8cdca` called with our own state, `io-mixer.md`, "Input Mixer") gives Return L/R as a mixer source of its own.
  - The stock aux sum is turned off by leaving `returnType` at 0 (Return) while an HXtra setting "Aux In → Phones" is On. Then nothing stock sums it, and the mixer's phones rows add it.
  - Its level is the phones rows' Return level. The knob applies as on the phones.
- **Steps:**
  1. Find the aux sum in blob 1's root list (which members read port 4 with `returnType` = 1).
  2. Add Return L/R as mixer sources 5 and 6: rows of 6 levels, 36 crosspoints, level codes still under 2^24.
  3. The setting.
  4. Unit test: aux into the phones alone, Main without it.
- **Risk:** a Return block in the preset reads port 4 too. Reading the port is harmless; summing must be ours alone.

### #190 Phones Monitor: Dry and Input options — M, after (b)

- **Goal:** the phones carry the guitar jacks raw (Dry) or the Input block's output (Input), as a splitter.
- **Known:** Phones Monitor is `phonesSelect` (slot 60: 1 Main, 2 FX Send). A new value can't be added to the app parameter, because blob 1 can't change.
- **Design:**
  - The Output Mixer's phones rows with two more sources:
    - **Dry:** the Input Mixer's own read of Main L/R (`0x8cdbb` with private state, ch 2 and 5).
    - **Input:** a copy of the Input block's output buffers 0 and 1, taken where the Input Mixer's mix point sits (its meters `0x2390`, members 34 and 37), after the gate and level.
  - The M4 side shows them as more Phones Monitor values, through an HXtra setting that drives the mixer's phones rows. It doesn't touch `phonesSelect`.
  - Mono/stereo: Dry follows the stock Input select's mono rule if found; else L to both.
- **Steps:** (b) first, then the two sources, the setting and the presets for the phones rows.

### #191 Volume Controls: an Off option — S/M

- **Goal:** the Volume knob does nothing.
- **Known:**
  - The knob's event writes I/O setting `0x9d` (`masterVolume`) through `0x28d93d8c` [hypothesis: the knob's handler, by the function pointer at `0x28d96d84`].
  - Blob 1 turns it into the phones' and Main's gains.
- **Design:** an M4 hook on that handler. While a new HXtra setting "Volume Knob: Off" is On, the event is dropped and `masterVolume` is set once to a fixed level (unity, or the level at the moment it was switched Off). Offer it inside Volume Knob Controls as a third value if the menu allows a virtual value on a stock setting; otherwise a separate setting beside it.
- **Steps:**
  1. Confirm the handler in `m4emu` (a class-4 event reaches `0x28d93d8c`).
  2. The hook and setting.
  3. Unit test: the knob turned, nothing changes; Off back to Main+HP restores the knob's position.
- **Risk:** the knob's position and the level disagree after Off → On, so the level should jump to the knob's position, ramped by the DSP's gain anyway.

### #192 Phones Send blocks — PR #224 (Phones block)

- PR #224 (dethmoth) adds a Phones block (Send/Return > Phones, preset ID 381) and Phones Monitor's HP Block value. It covers the stereo Phones Send.
- **Steps:**
  1. Review #224.
  2. The mono L/R variants and the "Phones/FX Send" split are new models or a mode knob on the same model (Entry 3 room: [resource-limits.md](resource-limits.md)).
  3. With the Output Mixer, #224's phones bus can be a source too, so a split to the phones and the Send can come from the mixer's rows instead of a block of its own.
- **Coordination:** #224 and the Output Mixer wrap the same primitives (`io-mixer.md`, "Coordination with the Phones block PR").

### #74 Per-preset L/R input and output selection, with footswitch control — M/L, (b) + (c)

- **Goal:** per preset, and live from a footswitch or MIDI: input L, R or both (Main and Return), and output L, R or both.
- **Design:** the Mixer block (Option B, `io-mixer.md`) holds the selection as parameters, so per preset, snapshots, footswitch and MIDI control come from stock Controller Assign.
  - **Input side:** the Input Mixer's levels (Main L, Main R, Return L, Return R → path L/R).
  - **Output side:** the Output Mixer's rows.
  - "L only" is one level at 0 dB and the other at −∞. A "Select" knob (L / R / Both) setting four levels at once keeps it to one footswitch.
- **Steps:**
  1. (b), the Input Mixer.
  2. (c), the block, with the Entry 3 measurement first.
  3. A select knob that writes several levels.
- **Risk:** Entry 3 room for the block's knobs.

### #148 Blend in the DI signal (bass) — M, after (b)

- **Goal:** the unprocessed input mixed into the output, with its own level, optional low/high-pass, and a delay to line it up with the processed signal's latency.
- **Design:**
  - The dry input as an Output Mixer source (as in #190).
  - A DI path in `io_mix.asm`: a 2-pole HP and LP (biquads, coefficients from the M4 as level codes do), and a delay line in DDR2 of up to a few ms in 0.1 ms steps (5 samples at 48 kHz).
  - Levels per jack as any source.
- **Steps:** (b); the source; the filters and delay (ssim-tested against `tools` biquad helpers, PR #200's tools); the settings or the Mixer block's knobs.
- **Cost:** about 20 instructions a sample for the filters. Block 3 room: the delay line goes in DDR2.

### #133 Main+Snd: a Send feed before Global EQ and the knob (FOH) — S/M, with (a)

- **Known:** `main_send.asm` keeps USB out's input (`0x2aac`): Main before Global EQ, and before the knob, at least with the knob on Phones (the issue's notes).
- **Design:** that copy as two more Output Mixer sources (A pre-EQ L/R), not scaled by the knob. FOH is then `send_l = a_pre_l` and `send_r = a_pre_r` at 0 dB, with Main as usual. Without the mixer: a fifth Path A Out value, "Main+FOH", in `main_send.asm`.
- **Steps:**
  1. Measure whether `0x2aac`'s input follows the knob with Main+HP (on the unit, the issue's open question).
  2. The source in `io_mix.asm`: the copy kept in the same block, since `0x2aac` runs first.
  3. A test.

## Footswitches, snapshots and controls

### #204 Long press duration — S

- **Known:** `src/m4/long_press.s` holds the hold settings (`hold_ids`, `hold_defaults`) and the hold timing ([features/long-press.md](features/long-press.md); the touch hold and stock hold codes, [m4/footswitches.md](m4/footswitches.md)).
- **Design:** a virtual setting "Hold Time" (e.g. 300, 400, 500, 750, 1000 ms; 4 bits in long press's container 108, bits 20..23) read where the hold threshold is compared. If the stock key task generates the hold (type 5 events), the threshold may be a stock constant: patch its literal through the setting at boot.
- **Steps:**
  1. Find the threshold (where type 5 is raised, or long press's own timer).
  2. The setting.
  3. An `m4emu` test of a hold just under and over.
- **Risk:** if the stock hold time is shared with other holds (e.g. TAP hold to tuner), the setting changes those too. Say so in its label.

### #151 Disable preset navigation on adjacent footswitches — S/M

- **Goal:** pressing FS1+FS2 (or FS2+FS3) together doesn't open the bank/preset navigation.
- **Design:** find the combination's handler in the key events (the event handler and key task, [m4/footswitches.md](m4/footswitches.md)), and a virtual setting "FS Combo Nav" (On/Off) that drops the combination's event, so each footswitch acts alone.
- **Steps:**
  1. In `m4emu`, post FS1 and FS2 down together and trace the call that opens the navigation view.
  2. A chain on that call, gated by the setting.
  3. Unit test in Stomp and Snapshot modes.
- **Risk:** the combination is also how some users reach navigation on purpose. It stays On by default.

### #99 EXP fallback when no pedal is connected — R

- **Goal:** a set EXP position (e.g. heel) when no pedal is plugged in, at boot too.
- **Steps:**
  1. Find the EXP read: the ADC value per pedal and whether the firmware detects a pedal (a TRS ring sense, or a value at the rail).
  2. A virtual setting per pedal: Fallback Off / 0 % / 100 % / Last. When "not connected" is detected, the value is replaced before it reaches the controller lookup `0x28dde408`.
- **Risk:** detection: an unplugged jack may read like a pedal at toe. Measure on the unit with and without a pedal.

### #202 Resistor-ladder aux switches on the EXP jack — R/M

- **Goal:** several passive switches on one TRS jack, each its own assignable function.
- **Design:** read the raw EXP value (as #99). A ladder's switches give distinct voltage bands; a calibration page records each band. Each band drives a virtual footswitch (long press's FS6..FS10, CC 20..24 internally, [features/long-press.md](features/long-press.md)) through `0x28dde408`.
- **Steps:**
  1. The raw value's path and its resolution, from #99's research.
  2. Calibrate with the Morningstar references in the issue.
  3. The band → FS mapping.
- **Risk:** debounce, and the EXP pedal's own function on that jack must be off.

### #112 MIDI out from the footswitches — M

- **Goal:** footswitches (FS6..FS10 holds included) send MIDI to other pedals.
- **Known:** the Command Center already sends CC/PC from FS1..FS5 (types 1, 2..; [m4/command-center.md](m4/command-center.md)). PR #223's MIDI block sends CC/PC out of MIDI Out and USB on a block's on/off.
- **Design:** let long press's hold functions include "Command Center slot k", so a hold fires that slot's stock command (MIDI CC, PC, MMC). FS6..FS10 then send MIDI without new MIDI code, using the Command Center's own editor for the message.
- **Steps:** review #223 (it already has the send path); a hold function type "CC slot"; tests in `m4emu` that the slot's fire is reached.

### #82 Improved looper support — R

- **Goal:** a clear without holding while playing; tempo sync to external clock.
- **Known:** the looper's state was mapped; a quantize attempt froze the unit twice (the issue's comment). PR #171 (Looper: clear a stopped loop silently, double press stops) is open.
- **Steps:**
  1. Review #171.
  2. Clear by MIDI CC: the stock looper CCs (60..68 in the global range) may already include Clear. Document it if so.
  3. Tempo sync: research only, given the freezes; the safe path is a quantized start from the beat (`tempo-and-leds.md`'s beat), not changing the loop's length.

### #201 Timed parameter changes (ramps) — L/R

- **Goal:** on a CC or footswitch, a parameter ramps from A to B over T seconds (whammy rise, delay time sweep).
- **Design:** an M4 task (the UI tick, 100 Hz, [features/screen-mirror.md](features/screen-mirror.md)) that steps a controller value toward its target each tick through `0x28dde408`'s parameter path, for assignments marked as ramped. The ramp's time and its trigger need storage per assignment: per-preset storage is the hard part (#152's concern too).
- **Steps:**
  1. A global "Ramp Time" applied to one controller (e.g. EXP 2 virtual), as a proof.
  2. Per-assignment storage research.
- **Risk:** 100 Hz steps are audible on pitch; the DSP smooths most parameters, but check.

### #205 LFO controls — L/R

- **Goal:** an LFO (sine, square, saw, S&H; rate, depth) on any parameter.
- **Design:** the same M4 tick engine as #201, with the LFO as a virtual controller (say "LFO 1") that the Controller Assign lists beside EXP 1/2. Parameter controllers are 0 None, 1-2 EXP, 3-7 FS, 8 MIDI CC, 9 Snapshot ([m4/footswitches.md](m4/footswitches.md)). A new controller number needs room in the controller menus, as FS6..10 found none (the same doc), so the first version drives a MIDI CC internally (`0x28dde408(…, 8, cc, value)`), and the user assigns that CC.
- **Steps:**
  1. A global LFO driving CC 25 at a rate and shape from settings.
  2. Tempo sync from the BPM.
  3. Per-preset settings later.
- **Risk:** M4 load at 100 Hz is small; parameter zipper noise as in #201.

### #104 Snapshots 4-6 in menus (Command Center, preset list) — S/M

- "Next/previous" through 4..6 is done in 1.2 (the issue's comment).
- **Left:** the Command Center's snapshot command and the preset list's tile (#177).
- **Design:** the Command Center's snapshot action byte (`0x28de59a8`, 3..5 for snapshots 1..3, [m4/snapshots.md](m4/snapshots.md)) extended with 6..8 for 4..6 through More Snapshots' select, and the knob's value list grown (as Tap command grew the Command knob, [features/tap-command.md](features/tap-command.md)).
- **Steps:** the knob list, the fire path, and the label.

### #177 More snapshots: the preset list's Snapshot tile shows 1-3 for 4-6 (bug) — S

- The tile's paint reads the stock current snapshot (0..2). Chain it as the top icon already is for 4..6 ([features/more-snapshots.md](features/more-snapshots.md)) and draw camera 4..6.
- **Steps:** find the tile's paint call (preset list view, Knob 2 tile); reuse the top icon's lookup; an `m4emu` test.

### #179 More snapshots: after a flip, FS1/FS2 shows the snapshot just left (bug) — S

- The label and LED refresh after a flip uses the snapshot index from before the flip for the footswitch the target doesn't occupy.
- **Steps:**
  1. Reproduce in `m4emu` with the issue's names and colours.
  2. Find the refresh order: the flip's select vs. the footswitch label refresh.
  3. Refresh after the select, or refresh both FS1 and FS2.
  4. The issue's exact sequence as a test.

### #203 Plate Reverb noise on snapshots 4-6 (bug) — R

- **Report:** noise on switching to snapshots 4..6 with Plate Reverb on.
- [hypothesis] More Snapshots' records for 4..6 hold parameter values the reverb gets out of range or uninitialised (e.g. a snapshot-controlled parameter never written for 4..6), or a reverb state is not reset when 4..6 apply.
- **Steps:**
  1. Reproduce (a preset with Plate and 6 snapshots).
  2. Dump the snapshot records 4..6 against 1..3 for the Plate's parameters.
  3. Check that a snapshot 4..6 apply sends the same parameter set as a stock one.
  4. Fix the record initialisation (copy from snapshot 1 on first use).
- Other reverbs and delays need the same check.

### #98 Snapshots to 9 — R/L

- Builds on More Snapshots' storage. 4..6 already needed records the preset doesn't have.
- **Steps:**
  1. Find where 4..6 live and whether the same room holds 7..9.
  2. The footswitch paging (a third page).
  3. CC 69 values 6..8.
- **Risk:** preset size, and HX Edit (it keeps 1..3 only, #152).

## Display

### #116 Input and output level meters on the Home screen — M

- **Known:** the GR meter's whole path exists: DSP → M4 frame words 216..218, 250, 251, the meter drawing on the Home screen ([features/gr-meter.md](features/gr-meter.md)). Frame words 201..215, 219..249 and 252 are free ([resource-limits.md](resource-limits.md)).
- **Design:**
  - The Output Mixer already touches every jack's samples: a peak per jack per block (6 words) costs a few instructions.
  - The input peaks come from the Input Mixer's readers or the Input block's meters (`0x2390`).
  - The frame-tail writer sends them in free words. The M4 draws two thin bars (in, out) where the GR meter draws, or beside it. Settings: Off / Input / Output / Both, and the position, from the GR meter's.
- **Steps:**
  1. Peaks in `io_mix.asm` (for out) and the reader (for in).
  2. The frame words.
  3. The bar paint, reusing `gr_meter.s`.
  4. Clip indication: hold the peak's red for 1 s.
- **Risk:** screen room (the issue's comments). Off by default.

### #154 Clearer bypassed blocks on the Home screen — S/M

- **Design:** the block tile's paint draws bypassed blocks dimmed. Chain the tile paint so that a bypassed block keeps full colour with a diagonal slash or an X, as the issue's mock-up shows, under a virtual setting (Dim / Slash / X).
- **Steps:**
  1. Find the tile paint and its bypass test (`0x28e04514` reads a block's state, [m4/footswitches.md](m4/footswitches.md)).
  2. Draw a line or X with the existing line primitive (the breathing line's drawing).
  3. Unit check of contrast.

### #144 Label Color: pick the colour — S

- **Known:** `label_color.s` draws in the fixed `TEAL` (`label.inc`).
- **Design:** a virtual setting in Displays, "HXtra Labels": the Tap LED palette, plus White (off). Its value replaces the constant through a small lookup.
- **Steps:**
  1. A setting in a new container's bits, or Displays' (`tap_color` uses 111).
  2. `label_colour` reads it.
  3. The test's colour expectations take it.

### #150 Model pictures (Stadium images) — PR #213

- PR #213 ("Add Model Pictures as an HXtra feature") is open. **Step:** review it. Storage (Entry 8 images) and display time are its main questions.

### #17 Emoji in the character picker — R/S

- **Steps:**
  1. Find the picker's character table (the naming views).
  2. Add slots `0x01..` that the splash feature filled.
  3. Check that every place that draws a name (preset list, Home, HX Edit's view of names) copes with control-code characters.
  4. HX Edit and preset files keep bytes as they are [hypothesis]; check that nothing strips them.

## Models and blocks

### #197 A stereo Metronome — M

- The Metronome is mono: (L+R)/2 plus the click.
- **Design:** a stereo variant of the click kernel (`src/sharc/click.asm`) that adds the click to L and R alike and passes each side through. It's a second model (a preset ID and Entry 3 room, [resource-limits.md](resource-limits.md)) or, better, a mode on the same model if its I/O type can be stereo.
- **Steps:**
  1. Read how the mono model's I/O type is set (Entry 3 model record).
  2. A stereo copy of the composite.
  3. Measure Entry 3 (the issue's comment found dead space that can be given back: check that measurement first).

### #194 The Metronome can't be added with a looper in the preset (bug) — fixed in #196

- The issue's comment: #196 moves the Metronome to a folder of its own under Volume/Pan. **Step:** close with #196's merge, after a check on the unit.

### #184 GR meter: Red Squeeze reads ~10 dB at any level (bug) — S/R

- **Known:** the Kinky Comp, Ampeg Opto Comp and Red Squeeze share core `0x2710` (`frame_probe.asm`, FP_KIND 2), and the meter's reading is the core's gain.
- [hypothesis] The Red Squeeze's core runs a fixed makeup or input pad inside the gain word, so the meter needs a per-model offset, or a different word for the Red Squeeze.
- **Steps:**
  1. Run the issue's measurement in ssim with the core's stock code (`tests/test_gr.py`'s harness): Red Squeeze's settings, a sine at −40 dBFS.
  2. Compare its gain word against output/input.
  3. Subtract the static part per model.

### #77 Custom "double" blocks — L/R

- **Goal:** two effects in one block, combined on a browser page.
- **Design:** a composite model whose blob 0 composite chains two stock composites, with a subset of both knobs (the NAM and Metronome models show how models and composites are added). The browser page picks the pair and the knobs, and `build.py` makes the model.
- **Costs per double:** a preset ID (8 left), Entry 3 room, DSP time of both.
- **Steps:**
  1. One hard-coded pair (e.g. a compressor into a drive) as a proof.
  2. The page.
- **Risk:** Entry 3 and preset IDs make it a handful of doubles, not many.

### #180 Freeze pedal — S (docs)

- The comments point at Poly Sustain and Tessellator, which do it. **Step:** answer with how to set either up as a freeze (a footswitch on its Sustain), and close unless something is missing.

## Infrastructure, HX Edit and the project

### #218 HX Edit glitchy with HXtra (bug) and #152 HXtra-aware backup/restore — R, coordinate

- A contributor is building an HX Edit companion that handles presets with HXtra's parameters (the comments on both).
- **Steps:**
  1. Ask them for the list of what HX Edit trips on (NAM and Metronome models, snapshots 4..6, virtual Global Settings).
  2. Document each in `HX_EDIT_DROPS_NAM.md`'s style.
  3. For backup, list every HXtra store: the virtual settings' containers 105..116, the snapshot records 4..6, and the Mixer block's parameters if built.
- For #218 itself: reproduce with a minimal build (one feature at a time) to find which feature breaks HX Edit's view.

### #178 Run from RAM: the device not offered in Chrome (WinUSB) — S (docs)

- The reporter fixed it by installing WinUSB on the boot-mode device with Zadig; a doc PR was offered.
- **Steps:** add it to the RAM-run docs' Windows section, with a warning to pick the LPC boot device and not the Line 6 audio device (whose driver this repo's notes say must not be disturbed mid-audio).

### #215 Entry 2: a per-option budget — S

- **Design:** record each DSP option's Entry 2 bytes, as `block3.cost` records Block 3 words:
  - `block3.ldr(secs)`'s blocks give the bytes exactly (6 per instruction, 4 per data word, 12 per zero-fill block, plus headers).
  - `m4cache.json`'s dsp section gets an `entry2` cost per feature, and the page checks the sum against the room.
  - DDR2 control code is counted too (it's Entry 2 bytes, not Block 3).
- **Steps:** a `block3.entry2_bytes(flag)`; the page's check; a test that every feature's figure matches a built image's Entry 2 growth.

### #216 hx_devtest fails on unit settings — S

- Each failure has a known cause in the issue:
  - Stomp footswitch mode assumed;
  - Tap LED Color moved to knob 2 in #136;
  - a DSP meter font setting.
- **Steps:**
  1. The harness sets Footswitch Mode to Stomp at the start and restores it.
  2. Find knobs by label, not by number.
  3. Read the font setting before comparing.

### #222 Track HX Stomp XL support PRs

- A tracking issue for #211 and its follow-ons. **Step:** review in the listed order; nothing to design here.

### #208 Real block names: editable names, more devices

- An offer to help from the HX Model Renamer author. **Steps:** decide which of the three features to accept (editable names and saved name sets on the setup page; display names; HX Effects and Stomp XL), then invite PRs.

### #209 A Discord server

- A project decision for the maintainer; nothing to build.
