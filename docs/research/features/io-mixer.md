# I/O mixer

Input, Split and Output mixer blocks, so that the HX Stomp takes all four jack inputs at once, mixes them down to two channels, processes those on separate paths, and sends four channels out to any of the six output channels (Main L/R, Send L/R, phones L/R). The request, with the levels each block would hold, is the user's feature request of 2026-11-28. Built so far: the Output Mixer's DSP side (`HX_IO_MIX`, below), its levels settable at run time. Next: its M4 side (a Mixer page, storage, MIDI), then the Input and Split Mixers. Status tags as in [conventions.md](../conventions.md).

## What limits the design [verified offline unless tagged]

- **No new app parameters, but new block models are possible.** Blob 1 (the app graph) cannot change at all ([sharc/usb-routing.md](../sharc/usb-routing.md), "Blob 1 cannot change"), so the I/O blocks and their parameters stay as they are. New *effect* models can be added, though, as NAM, the Metronome and the open MIDI block (#223) and Phones block (#224) PRs do (`tools/fx_block.py`); HX Edit drops models it doesn't know ([HX_EDIT_DROPS_NAM.md](../HX_EDIT_DROPS_NAM.md)). So the levels can come from Global Settings (as Path A Out does), from a stock block's parameters taken over (as Input SC does on the Noise Gate), or from a Mixer block model of our own ("Option B" below).
- **Global Settings IDs are scarce, and stored bits more so.** Virtual IDs run 0xcc..0xf9 (46); after this branch's `0xe6` (Output Mixer), 19 are left. The range can likely grow ("More room for settings" below). The request's levels number 8 (input) + 4 per path (split) + 24 (output) = 40. The Output Mixer alone needs 24 levels × 7 bits = 168 bits of storage.
- **The transport to the DSP is one float.** The M4 reaches the DSP only through app parameters, and the one we can use is USB Input Trim (`usbInGain0_1`), which Path A Out already shares. The Output Mixer adds one more bit to that code (+16 × 1000), and level codes from 1,000,000 up (below).
- **DSP room.** The mixer costs 399 words of Block 3. Every DSP feature with the mixer takes 2,088 of the 2,528 words beside 2 NAM slots, leaving 440. Before every feature's control functions moved to DDR2 (`tools/block3.py`, "Control code in DDR2") the same selection needed 2,589 and did not fit.

## The Output Mixer (`HX_IO_MIX`) [verified offline, ssim: tests/test_io_mix.py; not yet on the unit]

- **What it does.** While Global Settings > Mixer > Output Mixer is On, each of the six jack channels plays its own mix of four sources:
  - **A L, A R:** the Main bus (path A's Output on Main L/R, with USB 1/2's playback in it);
  - **B L, B R:** the Send bus (path B's Output on Send; Send and FX Loop blocks' sends and USB 3/4's playback are in it too).

  Off, every jack is stock. On, every jack is mixed; until a level arrives, the mix is stock routing (Main and the phones from A, the Send from B).
- **Merged paths.** With path B merged into A (Output B = 0, or a merge before the Output), the whole processed signal is bus A; set A L/A R on any jacks, e.g. Main, the Send and the phones all at once. `test_merged_paths_reach_every_jack_at_run_time` checks it.
- **Levels at run time** [verified offline, ssim]. The M4 sends 1,000,000 + 128 × crosspoint + step on USB Input Trim (`tools/patch_usbmon.py` `level_code`). Crosspoint = row × 4 + source, rows in `MIX_DESTS` order (`main_l main_r send_l send_r phones_l phones_r`) and sources in `MIX_SOURCES` order (`a_l a_r b_l b_r`). Step 0 is silence, step n is n − 61 dB (−60..+12, 1 dB steps). `X_CTRL` (DDR2) keeps the level, converting dB by a 2^x series (within 0.1 %), and returns without the gain seeing the code, so the trim and the mode are untouched. Crosspoint 24 was the phones' mode, removed (the user, 2026-11-30): its codes are ignored.
- **First levels at build time.** `HX_IO_MIX` (`tools/patch_usbmon.py` `mix_rows`): `1` for stock routing, or rows `dest=src[:dB],src[:dB];...`, as before; a jack not named keeps stock routing. Kept for tests and test images; the unit's own levels come from the M4.
- **How.** The Main writer's (`0x2aa8`) and the Send writer's (`0x2aaa`) wrappers keep their 16-sample inputs (buses A and B). The phones' writer `0x2aab` runs last in a block ([sharc/usb-routing.md](../sharc/usb-routing.md), "Which writer is which"). After its ch 1, its wrapper rewrites the jack words of each row in use: FIX by 31, stride 2, clipped as the stock writers clip. The code is `src/sharc/io_mix.asm`, after `main_send.asm`; its hooks are `//MIX` lines in `usb_monitor.asm` and `main_send.asm`, live only with `HX_IO_MIX`, so a build without it is byte-for-byte as before.
- **Channels.** Main's ch 0 is Main L [verified on unit, 2026-11-29: built with ch 1 as L, the mixer's Main L/R and A L/R came out swapped together (a delay per side told them apart); `sharc/usb-routing.md`'s table said ch 1, from one recorder input]. The Send's ch 0 is Send L [verified on unit, the same table: check it]. The phones' ch 0 is taken as L [hypothesis]. `main_send.asm`'s `MAIN_FLIP` (Main+Snd) rests on the old reading too: check Main+Snd's Send L/R on the unit.
- **A knob press** (reset to default) now calls the slot's change (`0x28dceb30`), as a turn does, so the mixer hears it: on the unit, a reset changed the screen but not the sound.
- **The Volume knob turns every jack** (the user's ask, 2026-11-29).
  - Bus A reaches the writers past Main's Level gains, so it already carries Main's level. B is scaled by Main's level (`VOL_T`, as `main_send.asm` finds it) on Main and on the Send.
  - The phones take the phones' level: both sources get it, A with Main's level taken out (phones / Main, at most 1). A phones row is used only in a block where the phones' level was found (the Level gain that ran last before a phones writer wrote its input; root members 132 and 133 run right before the writers 134 and 135). Otherwise the phones stay stock, so a wrong guess can't put full level into headphones. (A mode 1, the phones on Main's level as Main, was removed: the user, 2026-11-30.)
  - **What this means with the stock Volume Knob Controls** [hypothesis, from blob 1's map: [sharc/usb-routing.md](../sharc/usb-routing.md), "The Volume knob in the app"]. The knob always sets the phones' level, and Main's too with Main+HP. So with the mixer, Main+HP puts the knob on every jack (Main, Send and phones together), and Phones puts it on the phones alone (Main and the Send fixed). The existing setting already is the choice the user asked for (D), with no new value. Phones mode 1 only matters with Volume Knob Controls on Phones, where it takes the knob off the phones too: probably useless, a candidate for removal.
  - Each level change ramps over the block.
- **Switching it.** The setting is `tools/features/io_mixer.py`: virtual ID `0xe6`, container 114 bits 0..1, in Ins/Outs after Path A Out (ORDER 101). It needs `HX_USB_MONITOR`. `src/m4/usb_monitor.s` sends trim + 1000 × (mode + 1 + 16 × Mixer). A turn of either setting sends again, and `X_CTRL` (DDR2) takes the bit off into `X_ON` before `CTRL_80` takes the mode.
- **Cost.** 399 words of Block 3 (USB monitoring 468 → 867 with it), plus 80 instructions in DDR2 (the level decoder). A block with every row in use runs about 6 × 16 × 22 ≈ 2,100 instructions, about 1.5 % of the SHARC's 150,000-cycle block at 450 MHz, plus four 16-sample copies [hypothesis: estimated, not measured].
- **Not covered.** USB to the computer stays stock: USB 1/2 is Main before the mix, USB 3/4 the Send bus. Output B must be on Send for path B to reach bus B on its own; with Output B = 0 path B merges into A. The Path A Out modes still act on the buses first: with Send/USB, path A is on bus B.

## The Input block [verified offline: Blob 0 composite `0x600000`, model 845, its member wiring; reading of the primitives with `visa_dis.py`]

- The jack readers are in Entry 2's 48-bit code:
  - `0x2a94` (`0x8cdbb`): Main L (ch 2, port 2) or Main R (ch 5, port 3). Each Main input is **two ADC words** (high and low gain), merged by a level-dependent crossfade (`R2 = R4·w0 + (1 − R4)·w1/16`, the peak in the instance's state words 1 and 2).
  - `0x2a97` (`0x8cdca`): Return L/R, a plain stereo read of port 4.
  - `0x2a9b`: USB 3..8 playback.
- In `0x600000` every reader writes a buffer, copy members (kind 1, conditional on the Input select) route them, and the sources feed `0x23a2` members. The block's output comes from two unconditional `0x23a1` members (33 → buffer 0, 36 → buffer 1), then a meter `0x2390`, a Level gain `0x80` and the gate composite `0x600014` on each side.
- `0x23a2` (`0x8dbfa`) writes its 16 samples into a PM ring (SIMD, so 8 transfers of pairs), and `0x23a1` (`0x8dbdc`) reads 16 back. Amp composites use the same pair (`0x600164`..), so they're a generic ring or delay-line pair, not specific to the Input block. [hypothesis] In the Input block they carry the selected source into the block's output.
- `0x238e` writes zeros: the silent source.

## Input Mixer [verified offline: ssim, `tests/test_io_mix.py`, and `m4emu`, `tests/test_usb_monitor.py`; not yet on the unit]

Built on branch `io-mixer-page` (`HX_IO_MIX`):

- **Readers** [verified offline: `visa_dis.py --pm 0x8cdbb..0x8ce10`]: the Main reader `0x8cdbb` takes `DM(0, I0)` as its channel (0..2 the first ADC buffer word `0xc5b4c`'s, 3..5 the second's, `0xc5b4d`; 2 and 5 are the dual-ADC inputs, Main L and Main R) and keeps the crossfade gain and the peak in `DM(1..2, I0)`; the Return reader `0x8cdca` reads `0xc5b4e` (+1 when `DM(0, I0)` isn't 0). Both write 16 floats at `I2` (post-modified) and return; neither touches `I4`, `I5` or `MODE1`.
- **The DSP** (`src/sharc/io_mix.asm`, `ENTRY_2A94`, `ENTRY_2A97`): while Input Mixer is On (`X_INON`), each reader call first runs what its registry entry had before (`CHAIN_2A94`: Input Sidechain's wrapper with `HX_GATE_SC`, which arms its meters, else the stock reader), then rewrites its 16 samples with its side's mix: L for Main L and Return L, R for the others. The four inputs are read once a block, by the stock readers' code with the mixer's own states (`X_IST`), into `X_A`/`X_B` (free until the output writers); the phones' writer, last in a block, clears the "read" flag. So whichever input the Input select routes, the Input block's L and R are the mix, and the meters, Level, gate and Input SC's key follow.
- **Levels:** crosspoints 25..32 of the level codes (`patch_usbmon.input_code`), On at 33 (`input_on_code`). The M4 sends them after the Output Mixer's, On last.
- **Settings** (`tools/features/input_mixer.py`): a section "Input Mixer": Mixer Input Off/On, and "Input L / Main L" … "Input R / Return R", Off or −60..+12 dB, defaults L ← Main L, R ← Main R. IDs `0x100..0x108`; On in container 132. The levels are **bytes 0..7 of HXtra's own store** (Globals file 7, `tools/features/hxtra_store.py`; record tag 1, `setting_ids.STORE`), since 2026-12-01 (the user, 2026-11-30: not in the containers). Until then they were bits 24..30 of containers 114, 115, 116, 132, 63, 74, 78, 101: those bits stay theirs (`setting_ids.MOVED`), and a level whose byte is missing or 0xff reads its old bits (behind 132's, 63's, 74's, 78's and 101's guards) or its default. The first change of any store field writes every one of them, so a unit keeps its levels across the move. A stock boot never reads file 7.
- **Cost:** Block 3 with both mixers: 291 data words and 492 instructions for `usb_monitor.asm` + `main_send.asm` + `io_mix.asm`; DSP time about four reader calls and 64 multiply-adds a block, plus one more reader call for each wrapped call [hypothesis: under 1 % of a block].
- **Not built:** per-input gates (one `0x2720` core per input before the mix, about 250 instructions a block, with their own threshold codes), and a ramp on a level change (the Output Mixer ramps; the Input Mixer steps).
- **On the unit:**
  1. With Input Mixer Off, every Input select is stock (Main, Return, Multi).
  2. On with the defaults: Input = Main L/R is unchanged; with a cable in Return only, set L ← Return L 0 dB: the Return plays through path A whatever the Input select.
  3. Input SC still keys from the input (it now hears the mix).
  4. The levels persist in the store [verified on the unit, 2026-12-01, RAM boots writing file 7's sectors only: `HXtra_store_2`, md5 `908b2cb1…`, a throwaway client that sets L ← Main L to its value + 1 through the engine]: boot 1 found no record, read 61 (the default, through the old bits) and wrote all eight levels (62, 0, 0, 0, 0, 61, 0, 0); boot 2 read 62 from the record. `HXtra_store_clean` (`408bf900…`) put the record back as 0xff bytes, and the level read 61 from its old place again. A real power-cycle with the levels: file 7 itself survived one (settings.md).
  5. No change in DSP %.

## Split Mixer: plan [hypothesis: not built]

- **What it is:** each path's input its own 4 → 2 mix, so path A and path B can start from different blends (for example path A from Main L, path B from the Return).
- **What's needed first, on the unit:**
  1. With path B split at the start (its own Input B), is Input B a second `0x600000` composite, so its readers are a second set of `0x2a94`/`0x2a97` calls in the block? [hypothesis: yes; `m4/split-routing.md`: input B is grid entry 10, its select key 5]
  2. Which Input block's readers run first in a block, path A's or B's?

  A probe image can answer both: count the reader calls between two phones-writer calls, and note each call's `I0`, into a DM log the RAM run reads back (as the Input SC and GR probes did).
- **Then the build** (small, on top of the Input Mixer): a reader-call counter that the phones' writer clears, and the instance `I0` of the block's first reader call. A call whose `I0` is in the other composite's range takes path B's rows, `X_INB` (8 more levels, crosspoints 34..41, the On moved to 42 or kept at 33 for both). 8 more settings need 8 more 7-bit fields: bits 24..30 of 105..113 (one field in each of 8 other features' containers), or the retired IDs 102/104/126/128 once checked (they have stock limits entries).
- **A split in the middle of a path** (a Y split after blocks): the split model's primitive isn't found yet; a 2 × 2 matrix there is a wrap of it, a separate study.

## The Mixer's M4 side: design and implementation plan [hypothesis: not built]

What the user asked for (2026-11-29): levels set on the unit, not at build time; a Mixer page, global first; a shortcut to it; −∞ and −60..+12 dB in 1 dB steps; every level adjustable by MIDI, through settings; the knob on every output, its choice in the stock Volume Knob Controls.

### Storage

- 24 levels of 74 steps (7 bits each) = 168 bits, plus Output Mixer On (2 bits, `0xe6`).
- **Plan: the levels as virtual settings, 7 bits each, in containers of their own.** A virtual setting gets the engine's storage, save, reset and repaint for free, and is reachable from MIDI and the page alike by its ID. Today's containers have about 188 free bits (bits 0..23 of 105..116 less what's used), with 115 and 116 whole. That is room for the 168 bits only by splitting the mixer over most containers. Better first: more containers, below.
- **Defaults:** stock routing (A L → Main L and phones L, B L → Send L, and the R side alike, at 0 dB; everything else −∞). So a first boot with the mixer On sounds like stock.

### More room for settings (the user's ask: research ways to expand the list) [verified offline unless tagged]

1. **More virtual IDs** (branch `io-mixer-ids`, 7268ca3, not merged into `io-mixer`).
   - GET_VALUE, the limits getter and the long label know no ID above `0xcb` up to `0x17d` (−3).
   - The menu's page tables hold halfword IDs, with `0x17e` for an empty slot, and the engine's table entries are 2-byte IDs.
   - **But the stock class function `0x28e20250` treats `0xfa..0x17d` as a range of its own:** it gives them class 0 (`subs r0,#0xfa; cmp r0,#0x83`), and only `0xcc..0xf9` get −3 [verified offline, emulated]. That's the likely reason the engine stopped at `0xf9`: Line 6 reserves 132 IDs there, unused on the HX Stomp as far as known.
   - **A scan of the stock M4 code** for `cmp`/`sub` with `#0xfa`, `#0xfb` and `#0x17d` [verified offline, capstone]:
     - The class function is the only ID use.
     - The other hits are values (±250 at `0x28dcd9ce`, colour math at `0x28dcde54..8c`, a 250 bound at `0x28dffa20`, a 250-byte loop at `0x28dc987c`) or literal pools decoded as code (`0x28e232fc`, `0x28e2339e`).
   - **The class function's 13 callers** include the controller code (`0x28dde63e`, `0x28dde756`; below). These would see class 0 for our IDs, as they already do for `0xcc..0xf9` in our builds, since the engine owns the class function.
   - The engine answers its own IDs' class itself, so `io-mixer-ids` widens `VIRTUAL_IDS` to `0xcc..0x17d` (178 IDs). `virtual_settings.s` compares against `VIRT_END` (`0x17e`, a Thumb-2 immediate), and the settings and Label Color tests pass, plus a test pinning the stock class facts.
   - **Before merging:** the 13 class callers read one by one, and, **on the unit**, a setting on `0x150`, turned, saved, power-cycled, and HX Edit connected.
2. **More containers: the retired IDs.**
   - The main store's other empty-label IDs all have stock reads or writes (`setting_ids.py free`: 21, 28, 85..93, 100), so they're not free.
   - The 11 IDs HXtra used and then retired (29, 63, 74, 78, 101, 102, 104, 120, 126, 128, 132; `setting_ids.IDS`) are int records that the Globals file saves. The boot-time bulk loop `0x28de9e5c` re-applies IDs 1..0x88 (skipping 45, 32..56 and 105..116): for each, `GET_VALUE(id, sp)`, then the stock setter `0x28e1f8f4(ctx, id, sp, 8)`.
   - **The setter doesn't clamp** [verified offline: disassembly of `0x28e1f8f4..0x28e1f93e`]. It reads the old value (`0x28e1ef64(id, sp)`; on failure it returns without writing), then hands the caller's value pointer unchanged to the store write `0x28e1f0d8` at `0x28e1f936`. The store write copies type and value as given (emulated: `test_stock_store_write_refuses_the_containers_and_the_variax_block` stores 7 into 74 and 120 as is). So the bulk loop writes each retired ID's 32-bit value back as it was. ID 74 kept a value through a power-cycle and a stock boot [verified on unit].
   - [hypothesis] After the write, the setter sends the change on (`0x28d96844`, a per-type `tbh`). For the retired IDs with no stock read or write (63, 74, 78, 101, 120, 132) nothing should act on it. 102, 104, 126 and 128 have stock 0..1 limits entries, and 29 has stock limits too. Prefer the first six: 6 × 32 = 192 bits, enough for the 168 bits of the mixer's levels.
   - **To do:** the engine's `CONTAINERS` grows to take these (a container table instead of a range), with the "first store writes the defaults" rule as for 105..116. **On the unit:** values written, power-cycled, a stock boot, back to HXtra.
3. **Containers' bits 24..31.**
   - The "bits 0..23" convention leaves 96 bits unused.
   - [hypothesis] The Globals file saves the record as an int, so all 32 bits survive. Check that `virtual_problems` and the msgpack writer (`0x28de90f0`, values by type) keep a value ≥ 2^24 exact. Ints should be fine; floats wouldn't be.
4. **Not one setting per value** (fallback). The page could pack several levels into one virtual ID's 32 bits, but then MIDI and the menu would have to edit a part of a setting. Keep it as a fallback only.

### The Mixer page

- **Where:** a new Global Settings category "Mixer", or Ins/Outs pages past Path A Out. The menu machinery already serves virtual settings on any category's pages (3 slots a page, `tools/patch_menu.py`).
  - **Option 1, the stock settings list.** 24 levels make 8 pages of 3 knobs, e.g. "Main L ← A L". It needs no new UI code at all, and every level gets the stock knob feel, click-to-default, save and repaint. Cost: page counts and labels only.
  - **Option 2, a grid page** (later): one screen with 6 jack columns and 4 source rows, the knobs picking a jack and a source. It's nicer to look at, but means own paint code, as the tuner's settings view has ([tuner-page.md](tuner-page.md)).
  - **Recommend Option 1 first:** it works with HX Edit's absence of support, MIDI and storage at once.
- **Built (Option 1), branch `io-mixer-page`** [verified offline: tests; not yet on the unit]:
  - `tools/features/output_mixer.py`: a Global Settings section "Output Mixer", 24 settings in `patch_usbmon.MIX_DESTS` × `MIX_SOURCES` order, labelled "Main L / A Left" and so on, each Off or −60..+12 dB (value = the level code's step), stock routing by default. Built with `HX_IO_MIX`; `WEB` False, as `io_mixer`.
  - Storage: virtual IDs `0xe7..0xfe`, 7 bits each: container 114 past `io_mixer.on`, 115, 116, then the guarded retired IDs 63, 74, 78, 101, 120 (132 stays free). This needs the widened ID range (branch `io-mixer-ids`).
  - **Guards** (`setting_ids.GUARDED`): a retired ID holds an earlier build's value or its stock limits value, so its container must hold `0b101` in bits 21..23, else the engine reads it as unset (every default), and the first store writes the guard with the defaults. No earlier value has those bits. Tests: `test_a_guarded_container_*`.
  - Value text: one 74-string table shared by all 24 (`patch_menu` now shares a table between settings with the same values), and the value-text cave compares IDs past `0xff` with `movw` + `cmp` (`test_value_text_serves_virtual_ids_past_0xff`).
  - **Sends** (`src/m4/usb_monitor.s`, `um_levels`): each send of path A's destination (a preset load, a boot, a Path A Out or Mixer change) sends the mode code and then all 24 level codes, so the trim's last word stays the mode code. A level's turn (`um_changed`, IDs `LEVEL_FIRST..+23`) forgets the mode code sent, so `um_apply` sends path A again. So the order question above is settled: the level codes never come last.
  - Image: `HXtra_io_mixers.hxf` (every feature, `HX_IO_MIX=1`: both mixers, the MIDI CCs), not loaded. (`HXtra_io_mix_page.hxf` was the page alone.)
  - **On the unit:** (1) the section shows 8 pages, values and labels; (2) a level turn changes the sound at once, with no burst or dropout; (3) the levels survive a power-cycle, and a stock boot and back, which tests the guard and the Globals load of bits 0..23 of retired IDs [hypothesis: the load keeps them]; (4) 25 sends per preset load cause no lag or lost message [hypothesis].
  - [hypothesis] A turn re-sends path A's destination, 26 messages per detent. If a fast turn lags, send only the turned level (it needs the app and parameter handle outside `um_send`: keep them from the last send).
- **Sending a level:** on each change of a mixer setting (`um_changed` already sees a change by ID), `usb_monitor.s` sends `level_code` for that crosspoint on USB Input Trim. Then it sends Path A Out's normal code again (trim + mode + Mixer), so the app's last value is a real trim. Otherwise a preset load could re-send a level code where a trim belongs [hypothesis: whether the app re-sends the last value on a preset load is not known for this parameter]. On boot, and on a preset load, all 24 levels go down again, 24 sends of the same function `um_send` uses. They're spaced if the app queue needs it [hypothesis].
- **Shortcut:**
  - Long press already gives each footswitch a Hold function (`long_press.fs1..fs5`).
  - Add "Mixer" to its list: a hold opens the Global Settings view on the Mixer page. Needs the view's open-at-category call, found from the stock HOME → Global Settings path ([m4/footswitches.md](../m4/footswitches.md)).
  - Alternative: a key combination, e.g. holding VIEW+ACTION.

### MIDI

- Stock MIDI receive (`0x28d9b89c`) keeps CC 0..3, 32 and 49..81 for global functions and sends every other CC to the controller lookup `0x28dde408` ([m4/footswitches.md](../m4/footswitches.md)).
- **MIDI Learn** (2026-12-01): a level's knob held on the Mixer page binds the next CC to it, kept in HXtra's store: [mixer-screen.md](mixer-screen.md), "MIDI Learn".
- **Lead: stock controllers can drive a setting** [verified offline: disassembly of `0x28dde408`'s cases].
  - A controller node (`0x28125d30 + 0xac + 0x48i`) of kind 1 (byte +0x28 = 1; kind 2 is a bypass) holds a halfword **setting ID** at +0x30.
  - When its CC arrives, the code (`0x28dde44a..0x28dde4d4`) reads that setting's limits (`0x28e20280(id, rec)` at `0x28dde4fe`) and scales the CC as min + (max − min) × CC/127 (`vfma`). For an int setting it converts the result to an int and adds the minimum (`0x28dde4a0`), into a `{type, value}` record.
  - Then, for kind 1 (`0x28dde4b6`): `0x28e0f9d8(rec, out)`, `SETTINGS_CTX` (`0x28e007ec`), and the **stock setter** `0x28e1f8f4(ctx, id, out, 0xb)` at `0x28dde4cc`, one of `setting_ids.SETTERS`.
  - The class function is read on the way too (`0x28dde63e`, `0x28dde756`).
  - So the firmware already has a "controller → global setting" path. [hypothesis] It's the Helix family's assignable globals, never offered on the Stomp's menus.
  - **The hook it needs is one call:**
    - The stock setter refuses virtual IDs, which is why features store through `hxtra_setting_set`.
    - Replace the BL at `0x28dde4cc` (`p.own_call`, as Label Color does) with a shim: a virtual ID goes to `virt_set` with the record's int, any other to `0x28e1f8f4` as before.
    - Then every HXtra setting, the mixer's 24 levels included, is MIDI-controllable through stock controller nodes. The engine's store, save and repaint follow, and `um_changed` sends the level to the DSP as on a knob turn.
  - **To do:**
    - ~~Learn how a kind-1 node is made~~ **Found** [verified offline: disassembly, 2026-11-29]: nodes are **decoded from each preset's controller section**. `0x28dddfb8(table, node, i, buf, pos*, end, ...)` is a msgpack decoder (map16 `0xde` or a fixmap, integer keys 0..13 through a `tbb`); it starts a node as kind 3 (none) at +0x28, and a key sets the kind, the setting ID at +0x30 (`strh` at `0x28dde10c`/`0x28dde2ee`) and the other fields. Its only caller, `0x28de0f24`, is called by the preset loader at `0x28deb2aa` with the parameter controllers' table (`0x28d9608c()` = `0x28125d30`), and once more at `0x28deb8fe` with a table from a literal (a template or default preset [hypothesis]). So the nodes are **per preset**, and a kind-1 node exists only when a preset file carries one. HX Edit and the Stomp's own Controller Assign never write kind 1 [hypothesis: the Stomp's menus offer only parameters and bypass].
    - **So, three ways to MIDI-control a level:**
      1. **Built** on `io-mixer-page` [verified on unit, 2026-11-30, `HXtra_mixer_page_5.hxf` (md5 `ed8715dc…`, 92f94d4): MIDI CCs 82-119; one CC 82 = 90 set A Left to −9 dB on the Main L page at once; sweeps of CC 82 over 0..127 at 20, 50, 100, 200 and about 550 CCs a second each ended on the right value (Off or +12 dB) with the page following and no hang; then 1,536 CCs interleaved on 82, 83, 106 and 112 at about 360 a second, then 106 on each, back to 0 dB, unit still responsive. The sound was not checked (no loopback). The older per-CC full send hung the unit on the 20/s sweep (`HXtra_mixer_page_4`)]: Mixer > MIDI CCs Mixer, Off (default), CC 82-119 or CC 90-127 (`output_mixer.CC_FIRST`, `N_CCS` 38: the 24 levels, then the six outputs' own levels, then the Input Mixer's eight; the windows avoid 0..3, 32, 49..81 and long press's 20..24). `usb_monitor.s um_midi` owns MIDI receive's one call of `0x28dde408` (`0x28d9b91a`): a CC in the window sets that level to round(CC/127 × 73) (0 Off, 127 +12 dB) through `hxtra_setting_set`, and sends path A again as a turn does; any other CC goes on to the controller assignments as before. Learn mode (`[table + 0x24b8]`) takes the stock path before the call, so it's unchanged. **On the unit:** a CC sets the level, no lag on a pedal sweep (each CC sends 26 messages [hypothesis: fine]), and MIDI receive's task may call `SET_OUTPUT` [hypothesis: the engine locks it, as the UI task's calls]. While Global Settings shows, a CC asks for a redraw, so the Mixer page follows it. **A CC sends its one level code** (`um_level_now`, on the trim handle the last send of path A used), not `um_apply`'s destination and all 39 codes: that, at a sweep of ~200 CCs a second from MIDI receive's task, hung the unit (USB MIDI and the editor channel both stopped answering) [verified on unit, HXtra_mixer_page_4.hxf, 2026-11-29]. Single CCs worked [verified on unit]. Why the fix should hold [verified offline, disassembly]: the stock CC path on the same task (`0x28dde408`) writes settings with the setter `0x28e1f8f4` and sets block parameters, which end in the per-parameter send `0x28df35e8` (`PARAM_SEND`, called by dozens of stock parameter setters) - the one call `um_level_now` makes - while `SET_OUTPUT` (`0x28e03c68`) is called only by the Output block's own UI (`0x28dd38xx`) and preset load (`0x28e1b6f8..0x28e1c514`), never from MIDI. The redraw request `0x28db8508` holds its own small mutex (`0x281f3720`) just to set two flags, then signals the UI; the paint loop holds another (`0x281f3d30`).
      1. (as designed) **Our own CC hook** (recommended for the global mixer): in MIDI receive (`0x28d9b89c`), before `0x28dde408`, a CC in the Mixer's CC range sets that level through `virt_set` (scaled 0..127 to the 74 steps, or CC value = step for 0..73) and sends it as a turn does. Global, independent of presets, no file format change. Needs the user's choice of CCs (24 consecutive CCs outside 0..3, 32 and 49..81, e.g. 20..43, or a setting "Mixer CC: Off, 20, 85, ...").
      2. **Runtime kind-1 nodes:** after each preset load, take free nodes (+0x44 = 0x40), fill kind 1, +0x30 the ID, +0x10 = 8 and +0x14 the CC, and link them on controller 8's list; then the 0x28dde4cc shim (above) sends virtual IDs to `virt_set`. More machinery than (1) for the same result, and up to 24 of the 64 nodes.
      3. **Kind-1 entries in presets:** per-preset MIDI maps, but our own writer of the stock controller section, and HX Edit's view of it is unknown. Only worth it with Option B's per-preset idea, which gets MIDI from Controller Assign anyway.
    - Make one for a virtual ID at boot, or from the Mixer page, with a CC.
    - Emulate a CC through `0x28dde408` onto it in `m4emu`.
    - Check that the field at +0x10 is 8 (MIDI CC) and +0x14 the CC, as for bypass nodes ([m4/footswitches.md](../m4/footswitches.md)).
- **Fallback: our own hook.** A chain on the receive before `0x28dde408`: a CC in the Mixer's range sets that level's virtual setting (`hxtra_setting_set`) and stops there.
  - The range is a setting: Mixer CC = Off / a first CC. The 24 levels take that CC and the 23 after it, e.g. CC 82..105, past the globals and the long press's 20..24.
  - CC value v → step round(v × 73 / 127): 0 is −∞, 127 is +12 dB.
  - The channel is the stock MIDI Base Channel. Mixer On takes one more CC.

### The Volume knob (D)

- Already covered by the stock Volume Knob Controls: Main+HP puts the knob on every jack with the mixer, and Phones keeps it on the phones (above). No new value needed. Check on the unit.
- If a third choice is wanted, "Main+Snd+HP" vs "Main+HP" without the Send, it would be a mixer setting, not a stock value. A stock value is an app parameter (`masterVolSelect`) whose select node has only two inputs.

### Option B: a Mixer block (per preset, MIDI for free) [hypothesis: not built; for the user's decision]

The user first pictured the mixer as options on the presets' IN and OUT blocks. Those can't change, but a new block model can carry the mixer instead:

- **What it is:** a Send/Return-category model ("Mixer"), built with `tools/fx_block.py` as #223 and #224 build theirs. Its DSP process passes audio through unchanged. Its parameters are the mixer's levels, and its control function (in DDR2, as `X_CTRL`) writes `X_ROWS`, as the level codes do now. The block is a control surface; the mixing stays at the writers, where both buses are.
- **What it gives, all from stock machinery:**
  - levels saved per preset;
  - snapshots changing levels (snapshot-controlled parameters);
  - **every level MIDI-controllable** through Controller Assign (MIDI CC), or on an EXP pedal or footswitch;
  - the block's own Edit view as the Mixer page: no settings IDs and no container bits at all, and no custom page code.
- **What it costs:**
  - one of the 8 free preset IDs, about 46 KB of Entry 0, about 15 KB of Entry 4 and 3,250 Blob 0 words ([resource-limits.md](../../resource-limits.md));
  - **Entry 3** [verified offline, 2026-11-29: `fx_block.add_block` from PR #223's branch on the stock image, float knobs]:
    - A first model costs +49,716 bytes with 1 knob, +49,924 with 5, +50,288 with 12 and +50,912 with 24. That's **52 bytes a knob**; most of the rest is add-model's copy of the string section and model table to the tail, which `fx_block` moves back home, so it's paid once per image.
    - So 24 knobs add about 1.2 KB over a 1-knob model, inside the 1..11 KB left past the default build ([resource-limits.md](../../resource-limits.md)) unless other new models take it first.
    - Stock models have up to 43 knobs (`HD2_SynthSubtractiveStereo`; `HD2_Synth3NoteGeneratorStereo` has 24), so 24 is an ordinary count.
  - **How the block reaches the mixer:** the block's kernel (its own primitive, as #223's) copies its 24 levels from its own DM (`DM(pid, I0)`) into `X_ROWS` each block. A block not seen for some blocks (a preset without it) returns the rows to stock routing. With two Mixer blocks in a preset, the last to run wins. No control function or code word is needed.
  - DSP time: a pass-through costs about nothing.
  - HX Edit drops the block from a preset it saves, as it drops NAM. The unit keeps it.
- **A preset without the block:** the mixer keeps stock routing (the default rows), or the global levels, if both are built. Decide.
- **Recommendation:**
  - Option B fits the asks (per preset, MIDI, on the blocks) better than the Global Settings page, and avoids the settings-room problem.
  - The global page (Option 1 above) needs the ID range widened, or the retired IDs as containers, before its 24 levels fit.
  - **Proposal:** build Option B first (the Entry 3 measurement above says it fits), and keep the global page as a fallback.

### Coordination with the Phones block PR (#224)

- #224 also wraps the phones' writer `0x2aab` and the Level gain's control function (`CTRL_80`), and carries its mode in the same USB Input Trim word: trim + 1000 × K, K = U + 5 × H.
- The Output Mixer's +16 × 1000 bit and its level codes (≥ 1,000,000) sit above #224's K range (K ≤ 14), so the codes can coexist. The wrappers must chain as #224 already chains `phones.asm` into `main_send.asm`'s `ENTRY_2AAB`: one wrapper per primitive, and one `X_CTRL`/`CTRL_80` split.
- Whichever merges second rebases onto the other. #224's phones bus is also a natural fifth source for the mixer (the Phones block's bus to any jack).

### Implementation order

1. Virtual IDs to `0x17d` (engine, menu, tests), and the container research above. **Done** on `io-mixer-ids`, for review.
2. 24 level settings and the Mixer category (Option 1), `level_code` sends in `usb_monitor.s`, re-sends on boot and on preset load. Tests in `m4emu`, as `tests/test_usb_monitor.py` does. **Done** on `io-mixer-page` (see "Built" above).
3. MIDI CC hook.
3b. **Done:** Input Mixer (DSP and M4), on `io-mixer-page`. Split Mixer: needs the probe above first.
4. Long-press "Mixer".
5. Unit tests (with the user): `HXtra_io_mix_2.hxf`'s checks below, then a build with the page.
6. Per-preset levels research: a hidden preset field, or the Input/Output blocks' own parameters taken over, as Input SC does on the Noise Gate.

## Next steps

1. **On the unit (with the user):** `HXtra_io_mix_2.hxf`, built at 575d445 (every feature, 2 NAM slots, rows `main_l=a_r;main_r=a_l;send_l=a_l:-6,b_l;send_r=a_r:-6,b_r;phones_l=b_l;phones_r=b_r`). It predates the run-time levels; the routing checks hold. Check:
   - the Main L/R swap;
   - path A at −6 dB on the Send jacks with path B (Output B = Send) at 0 dB;
   - the phones carrying only path B, following the knob (and confirm the phones' ch 0 is Left);
   - Output Mixer Off giving stock;
   - the Volume knob in both Volume Knob Controls settings.
2. **The M4 side**, in the order above.
3. **The Input Mixer**, as above, after a unit check of which Input composites run.

## Meters (`HX_IO_MIX`: `src/sharc/io_mix.asm` X_METER, `src/m4/mixer_meter.s`, `tools/features/mixer_meter.py`)

What the user asked for (2026-11-30): the mixer reads the signal live and shows peaking, and a shortcut pops up just the meters
over the current screen, to watch while changing other settings, as on a mixing desk. Their answers: a strip across the top;
meters after the fader (outputs as they leave the jacks), inputs at the jack.

- **DSP** [verified offline: ssim, `tests/test_io_mix.py`]: ten meters. The six jack channels' (Main L/R, Send L/R, phones L/R)
  come from their jack words after the phones' ch 1, the last writer in a block, so a meter shows what leaves the jack whether a
  mixer row rewrote it or the stock writer left it, the Output Mixer on or off. The four inputs' (Main L/R, Return L/R) come from
  the Input Mixer's own reads at the jack, which now run every block, the Input Mixer on or off; Off, the samples still go on as
  the stock reader left them. Each meter is a peak that falls 0.9995 a block (about 13 dB a second) with a clip hold of 3000
  blocks (1 s): an output from `0x7FFF0000` (full scale; the writers clip at `0x7fffff80`), an input from 1.0. Cost: 103 more
  instructions in Block 3 and 21 words; about 4 reader calls and 160 loop passes a block more than before.
- **To the M4** [verified on unit, 2026-11-30, `HXtra_meters_2`, md5 `b64ee2e2…`]: no scan. The stock send code keeps its two
  frame buffers at `DM(0xc4cc5) + k * DM(0xc4cc7)` ([m4/dsp-link.md](../m4/dsp-link.md)); in each whose first word is
  `0xFACEF00D` and last `0xD00FECAF`, X_METER writes word 219 (`0x4D` and a block count) and 220..229 (the peaks as floats, bit
  31 a held clip). The M4 reads them halfwords swapped, as the GR meter's. On the unit the strip's line stays grey (fresh counts
  arriving), where it turns red after 512 frames without one.
- **Screen** [verified offline: `tests/test_mixer_meter.py`; on the unit, below]: `mm_show`, before the UI loop's call that
  shows the buffer it painted (`0x28db80a8`, `bl 0x28d98730`), keeps the strip's 30 rows of every column and draws the strip
  over them; `mm_restore`, after the loop's lock before it paints (`0x28db8040`), puts those rows back into the buffer about to be
  painted (the loop's GPDMA copies each shown buffer into the next), so the views paint over stock pixels and the strip never
  stays behind. Five pairs, 64 px each: a 5x7 name, then L and R bars of 60 px, -54..+6 dB, 1 px a dB (log2 from the float's
  bits, within 0.5 dB), green, yellow from -18, orange from -6, a 0 dB tick; a held clip lights 0..+6 dB red and turns the name
  red. While the strip shows, the frame handler asks for a paint every 32 frames (about 30 a second).
- **Where it shows**: at the top while long_press's **Meters** function is on (a virtual footswitch FS6..FS10's Function, the
  value after Mixer; FS1..FS5 Hold reach them); at the bottom of the Mixer's drawn pages always, in the 30 rows the page leaves
  black (`mixer_page.s` mp_showing), so the page's title stays clear.
- **On the unit** (2026-11-30, `HXtra_meters_2` and `_3`, md5 `11fea70f…`, the page5 feature set): the strip draws over Home,
  Global Settings and the Mixer pages; off, Home's top comes back pixel for pixel; a preset change and back with it on, then off,
  leaves the screen clean; on the Mixer's Main L page it sits at the bottom with the title clear. A 440 Hz tone on USB 1/2 from
  Windows (winmm): MAIN and PHONES read -50 dB at -2 dBFS and nothing at -8 (the Volume knob was low: about 48 dB down), so 6 dB
  moved the reading past the -54 dB floor as expected. SEND showed only onsets (up to -23 dB at the tone's start and at a level
  change, then falling to nothing at the meter's release while the tone went on): what feeds the Send in that preset (path B)
  gates or ducks a steady tone [hypothesis; the user's preset, not looked into]. Not yet seen: an input meter (nothing plugged
  in), a clip, and the Edit view.
- **On the unit, day 2** (2026-11-30, `HXtra_meters_3`; tones from `sounddevice` in WASAPI exclusive mode, levels by MIDI CC):
  - Bus A already carries the Volume knob's cut, so every output's meter follows the knob; at a low knob, a -6 dBFS tone sat
    under the floor, and an A row to the Send at -20 dB showed nothing.
  - Main L / A Left at +12 dB (CC 82 = 127) drew MAIN L about 12 px longer than MAIN R at 0 dB: the bar's 1 dB a pixel holds.
  - **Clip** [verified]: A Left and A Right both +12 dB into Main L with a 0 dBFS tone lit the MAIN name and the bar's end,
    both cleared after the hold. **But the colours came out red and blue swapped**: the LCD's pixel keeps blue in bits
    11..15 (`image_store.pixel_rgb`), so yellow showed cyan and red showed blue. `mixer_meter.rgb565` now packs that order
    (`test_colours_are_the_lcd_pixel_order`); the fix is not yet seen on the unit.
  - **Release** [verified, mirror frames at about 11 a second]: after the tone stopped, MAIN fell from 49 px to 1 px in 3.6 s,
    13 dB a second as `DECAY` intends.
  - Still not seen then: an input meter and the Edit view (both seen with `HXtra_meters_4`, below).
- **On the unit, day 2 with `HXtra_meters_4`** (md5 `faaceee1…`, 755ed63; `tools/unit/stripread.py bars` reads every bar from
  mirror frames):
  - **Colours** [verified]: green, yellow, orange, red as meant; a clip turns the group's name red.
  - **RTN** [verified]: with the Send cabled to the Return, RTN L follows SEND L pixel for pixel; RTN R stays empty (the cable
    carries L only).
  - **Levels by CC, measured on the meters** [verified, -30 dBFS tone]: +12 dB on Main L / A Left moves MAIN L 12 px, 0 dB
    brings it back; both A rows at +12 dB give +18 dB (two equal sources); pairs of CCs, a 0 dBFS clip and a restore after it
    all land. A Left -> Send L at 0 dB lifts SEND L as expected, and off drops it back.
  - **IN** [verified]: a synth on the Input, a pulse every 2.65 s (90 bpm): IN L and R peak at about 28 px (-26 dBFS) and
    fall to 0 in about 2.3 s, before the next pulse; MAIN L follows at once, MAIN R about 0.4 s later and SEND (and RTN L
    through the cable) about 0.7 s later, the preset's delays. Every meter has now been seen working on the unit.
  - **Edit view** [verified]: with FS6 = Meters (FS1 Hold), the strip draws over the block edit view's title row and
    leaves the path diagram and parameters alone; it follows a tone live and falls at the usual rate; a parameter turn (L Fdbk
    0 -> 4% -> 0) repaints the parameter with the strip still in place; off, the title, preset number and the 34/75 counter come
    back whole.
  - **SEND in the user's "Mix" preset**: path B is a fully wet delay, so SEND shows the onset and the repeats, not a steady
    tone: that explains the overnight "onsets only".
  - **Seen once, not reproduced: every level change stopped reaching the DSP.** After a clip test the page and MIDI kept
    working (values shown), and the meters kept running, but the sound kept the +12/+12 levels through CCs, a page knob turn,
    Output Mixer Off and On, and a preset reload, until a RAM reboot. Replaying the same steps after the reboot (CC pairs, a 5 s
    0 dBFS tone with a mirror shot in the middle, the restore CCs) worked every time. [hypothesis] The M4's trim handle
    (`um_level_now` uses the one path A's last send used) went stale, or the transport parameter stopped being forwarded.
    Next time: read `um_level_now`'s handle and the last code over the editor channel before rebooting.
- **Flicker on the panel** (the user, 2026-11-30, `HXtra_meters_4`: the strip "flashing in front and behind" the views; every
  mirror frame looked right) [verified on unit, `flicker-diag` branch, `HXtra_flicker_diag2`]: the LCD controller (LPC43xx-style,
  `0x40008000`) takes a new `UPBASE` only at its next frame, so a buffer shown last stays on the panel up to a frame after the UI
  loop moved on, while the mirror reads `UPBASE`. Counted against `UPCURR` (`0x4000802c`, the address its DMA reads): 172 of 533
  restores wrote into the buffer the panel was reading, putting the views' pixels back under the strip on screen until the
  strip was drawn again. The stock paints do the same (66 of 1,068 shows) but change only a few pixels between buffers, so
  nothing shows. **Fix** (30b7ad6, c0230c7): `scan_wait` makes the restore wait, in 1 ms sleeps up to 25, until `UPCURR` has
  left the buffer. `HXtra_meters_6` (md5 `7a26084e…`): mirror frames all whole, the mirror's rate the same with the strip on and
  off (25..27 a second).
  - **A second case** (the user: IN and RTN still flickered while turning an amp's Gain on its edit view): with paints faster
    than frames the display driver keeps only the newest buffer shown, so the buffer about to be painted was sometimes the one
    `UPBASE` held for the next frame (23 restores in the user's session, `HXtra_flicker_diag3`). The flicker sat at the left
    because the panel scans from there. **Fix** (45d98e5): `scan_wait` also waits while the buffer is `UPBASE`, up to 50 ms.
    [verified on unit, `HXtra_flicker_diag4`, the same Gain turns]: no flicker seen; of 10,145 restores none went into `UPBASE`'s
    buffer or one being read, none timed out; 5,832 waited, at most 15 ms. `HXtra_meters_7` (md5 `decab7e3…`) is the same fix
    with the labels.
- **Seen once**: one mirror frame on Global Settings had the Home screen's snapshot camera drawn over the strip's PHONES end;
  later frames were clean. [hypothesis] A paint outside the UI loop's paint, or the mirror catching a buffer mid-copy.

## EXP pedals driving mixer levels [hypothesis: disassembly only, not built]

The stock Controller Assign can only target block parameters, so today an EXP pedal cannot move a mixer level (MIDI CCs from
outside can). The pedals reach the controllers through the same dispatch the MIDI CCs do, `0x28dde408(controllers, controller,
number, value)`: its only callers are MIDI receive (`0x28d9b91a`, controller 8), the footswitch path (`0x28dd123a`) and two
sites in one task loop, `0x28de12ba` (controller 1) and `0x28de1282` (controller 2), each run when a flag at `[x + 0x24ba]` /
`[x + 0x24bb]` is set, reading the pedal's value with `0x28db9270(pedal 0 or 1, &value)` first [verified offline]. So EXP 1 / EXP
2 are most likely controllers 1 and 2 there, and a feature could chain those two calls as `um_midi` owns MIDI's: a Mixer
setting per pedal naming a level (or an output's own level) that the pedal's value 0..1 sets, one code to the DSP a move, as a
CC does now. To check on the unit: that those sites run on a pedal move (not only on a preset load), the value's range, and how
often they fire during a sweep.

## More sources: where Aux In and pre-EQ Main are (for #207, #133, #190, #148) [verified offline, 2026-11-29: blob 1's parameter map and blob 0's root list, `tools/sharc/pmap_trace.py`, `root_members.py`, `wiring.py`]

Root members as `m<k>` (blob 1's slot k + 1); a buffer number is a slot reused down the list. Init records are (pid, value) pairs.

- **The Return jacks** are read once at the top of the app: `0x2a97` m2 and m3 → buffers 2 and 3. They then go three ways:
  - m15 / m16 `0x2aac` ch 6 / 7: the dry Return to **USB 7/8**, always.
  - m19 (`0x600008`, a `0x2338` per side) → m21 / m22 `0x25e6`: **mono buses 4 and 5**, which the Return and FX Loop blocks read (`0x2618` init 4/5 in `0x600035`, `0x600036`, `0x6000e1`, `0x6000e2`).
  - m24 (`0x600008`) → m25 `0x25e8`: **stereo bus 2, Main's bus** (path A's Main destination adds into it too; m88 `0x261a` reads it).
  - `returnType` (slot 54) writes m19's and m24's pid 1 (through op `0x25` → lookup `0x58`, and op `0x4e`): Return turns on the first route, Aux In the second [hypothesis on which value turns which on, by the stock behaviour: Aux In sums into Main, a Return block gets the jacks].
- **So Aux In joins Main ahead of everything on Main:** USB 1/2, Global EQ, the phones' Main monitor, the knob and the jacks. The Output Mixer's bus A already carries it; it can't be mixed back out.
- **#207 (Aux to the phones only), simplest form:** while an HXtra setting is on, m25's call adds into **stereo bus 1, the phones' bus** (m107 and m130 add into it, m131 reads it before the phones' gains m132/m133) instead of bus 2. m25 is the first `0x25e8` call of a block (no path block has run yet), so a wrapper on `0x25e8`'s process code can redirect its first call (flag cleared by the phones' writer, as `io_mix.asm` does) by setting k = 1. Then the aux reaches the phones only, after the knob's phones gain. Main, USB 1/2 and the Send don't get it. USB 7/8 still has it dry. Its own level would be one gain in that wrapper. With the Output Mixer, the Input Mixer's private Return read is the alternative (`issue-plans.md`), but that also needs `returnType` = Return, which hands the jacks to any Return block.
- **Main before Global EQ** (#133, a FOH Send): m88 → buffers 5, 6 → m89 / m90 `0x2aac` ch 0/1 (USB 1/2), then m93 `0x600012` (Global EQ) → 7, 8, then USB 1/2 playback is added (m97..m105), the phones' monitor (m107, into bus 1), Main's gains (m118, m122) and the writers (m125, m126). `main_send.asm` already keeps that USB 1/2 input as `S_USB12`: before Global EQ, the knob and USB playback. A Main+Snd "FOH" option is adding `S_USB12` into the Send words instead of `S_MAIN`, without `SEND_VOL`: a few instructions in `main_send.asm`, and one more Path A Out value or a setting.
- **The phones' Main monitor is after Global EQ and includes USB 1/2 playback** (m107 adds buffers 5, 6 after m105).
- Still to find for #190 / #148: the dry Main inputs on their way out to USB 5/6 (inside the Input block `0x600000`, not in the root list).
