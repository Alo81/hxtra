# I/O mixer

Input, Split and Output mixer blocks, so that the HX Stomp takes all four jack inputs at once, mixes them down to two channels, processes those on separate paths, and sends four channels out to any of the six output channels (Main L/R, Send L/R, phones L/R). The request, with the levels each block would hold, is the user's feature request of 2026-11-28. Built so far: the Output Mixer (`HX_IO_MIX`, below). Status tags as in [conventions.md](../conventions.md).

## What limits the design [verified offline unless tagged]

- **No new blocks or app parameters.** Blob 1 (the app graph) cannot change at all ([sharc/usb-routing.md](../sharc/usb-routing.md), "Blob 1 cannot change"), and HX Edit drops models it doesn't know ([HX_EDIT_DROPS_NAM.md](../HX_EDIT_DROPS_NAM.md)). So the mixers can't be new blocks in a preset. Their levels have to come from Global Settings (as Path A Out does), or from a stock block's parameters taken over (as Input SC does on the Noise Gate).
- **Global Settings IDs are scarce.** Virtual IDs run 0xcc..0xf9 (46). After this branch's `0xe6` (Output Mixer), 19 are left for every future feature. The request's levels number 8 (input) + 4 per path (split) + 24 (output, both paths, phones included) = 40, so one ID per level doesn't fit. Each setting also stores its own value strings, 20 bytes each.
- **The transport to the DSP is one float.** The M4 reaches the DSP only through app parameters, and the one we can use is USB Input Trim (`usbInGain0_1`), which Path A Out already shares. The Output Mixer adds one more bit to that code (+16 × 1000). A level table needs either more codes on the same float (an index and a level per send, which `X_CTRL` could decode; see "Next steps") or rows built in at build time, as now.
- **DSP room.** The mixer costs 399 words of Block 3. Every DSP feature with the mixer takes 2,088 of the 2,528 words beside 2 NAM slots, leaving 440. Before every feature's control functions moved to DDR2 (`tools/block3.py`, "Control code in DDR2") the same selection needed 2,589 and did not fit.

## The Output Mixer (`HX_IO_MIX`) [verified offline, ssim: tests/test_io_mix.py; not yet on the unit]

- **What it does.** While Global Settings > Ins/Outs > Output Mixer is On, each of the six jack channels plays its own mix of four sources:
  - **A L, A R:** the Main bus (path A's Output on Main L/R, with USB 1/2's playback in it);
  - **B L, B R:** the Send bus (path B's Output on Send; Send and FX Loop blocks' sends and USB 3/4's playback are in it too).

  A channel with no row stays as the stock writer left it. Off, every jack is stock.
- **The rows** come from `HX_IO_MIX` at build time (`tools/patch_usbmon.py` `mix_rows`). The text is `dest=src[:dB],src[:dB];...`, with dest one of `main_l main_r send_l send_r phones_l phones_r` and src one of `a_l a_r b_l b_r`. A source with no dB is at 0 dB, a source not named is silent, and levels go up to +12 dB. Two examples:
  - `HX_IO_MIX='send_l=b_l,a_l:-6;send_r=b_r,a_r:-6'`: the Send jacks carry path B plus path A at -6 dB, and Main is stock.
  - `HX_IO_MIX=1`: no rows (every jack stock), only the setting.
- **How.** The Main writer's (`0x2aa8`) and the Send writer's (`0x2aaa`) wrappers keep their 16-sample inputs (buses A and B). The phones' writer `0x2aab` runs last in a block ([sharc/usb-routing.md](../sharc/usb-routing.md), "Which writer is which"). After its ch 1, its wrapper rewrites the jack words of each row in use: FIX by 31, stride 2, clipped as the stock writers clip. The code is `src/sharc/io_mix.asm`, after `main_send.asm`; its hooks are `//MIX` lines in `usb_monitor.asm` and `main_send.asm`, live only with `HX_IO_MIX`, so a build without it is byte-for-byte as before.
- **Channels.** Main's ch 1 is Main L and the Send's ch 0 is Send L [verified on unit]. The phones' ch 0 is taken as L [hypothesis].
- **The Volume knob.**
  - Bus A reaches the writers past Main's Level gains, so it already carries Main's level.
  - On the Main jacks, B is scaled by Main's level (`VOL_T`, as `main_send.asm` finds it). So the knob turns the whole Main mix, as it turns stock Main with Volume Knob Controls = Main+HP.
  - On the Send jacks, B is as it comes (the knob is not on the stock Send), and A carries Main's level, as Main+Snd does.
  - On the phones, both get the phones' level, and A has Main's level taken out (phones / Main, at most 1). A phones row is used only in a block where the phones' level was found, that is, where the Level gain that ran last before a phones writer wrote that writer's input (root members 132 and 133 run right before the writers 134 and 135). Otherwise the phones stay stock, so a wrong guess can't put full level into headphones.
  - Each level change ramps over the block.
- **Switching it.** The setting is `tools/features/io_mixer.py`: virtual ID `0xe6`, container 114 bits 0..1, in Ins/Outs after Path A Out (ORDER 101). It needs `HX_USB_MONITOR`. `src/m4/usb_monitor.s` sends trim + 1000 × (mode + 1 + 16 × Mixer). A turn of either setting sends again, and `X_CTRL` (DDR2) takes the bit off into `X_ON` before `CTRL_80` takes the mode.
- **Cost.** 399 words of Block 3 (USB monitoring 468 → 867 with it), plus 18 instructions in DDR2. A block with every row in use runs about 6 × 16 × 22 ≈ 2,100 instructions, about 1.5 % of the SHARC's 150,000-cycle block at 450 MHz, plus four 16-sample copies [hypothesis: estimated, not measured].
- **Not covered.** USB to the computer stays stock: USB 1/2 is Main before the mix, USB 3/4 the Send bus. Output B must be on Send for path B to reach bus B on its own; with Output B = 0 path B merges into A. The Path A Out modes still act on the buses first: with Send/USB, path A is on bus B.

## The Input block [verified offline: Blob 0 composite `0x600000`, model 845, its member wiring; reading of the primitives with `visa_dis.py`]

- The jack readers are in Entry 2's 48-bit code:
  - `0x2a94` (`0x8cdbb`): Main L (ch 2, port 2) or Main R (ch 5, port 3). Each Main input is **two ADC words** (high and low gain), merged by a level-dependent crossfade (`R2 = R4·w0 + (1 − R4)·w1/16`, the peak in the instance's state words 1 and 2).
  - `0x2a97` (`0x8cdca`): Return L/R, a plain stereo read of port 4.
  - `0x2a9b`: USB 3..8 playback.
- In `0x600000` every reader writes a buffer, copy members (kind 1, conditional on the Input select) route them, and the sources feed `0x23a2` members. The block's output comes from two unconditional `0x23a1` members (33 → buffer 0, 36 → buffer 1), then a meter `0x2390`, a Level gain `0x80` and the gate composite `0x600014` on each side.
- `0x23a2` (`0x8dbfa`) writes its 16 samples into a PM ring (SIMD, so 8 transfers of pairs), and `0x23a1` (`0x8dbdc`) reads 16 back. Amp composites use the same pair (`0x600164`..), so they're a generic ring or delay-line pair, not specific to the Input block. [hypothesis] In the Input block they carry the selected source into the block's output.
- `0x238e` writes zeros: the silent source.

## Input Mixer: the proposed design [hypothesis: not built]

1. **The four inputs every block, whatever the Input select says.** Our own code calls the stock reader code with **its own state**: `0x8cdbb` with a 3-word state for ch 2 and ch 5 (so the dual-ADC merge is exact, peak tracking included), and `0x8cdca` for Return ch 0 and 1. The readers only read the SPORT DMA buffers, so an extra call takes nothing from the stock instances. Cost: four 16-sample reads a block.
2. **The mix point.** The Input block's two meters `0x2390` (members 34 and 37) read buffers 0 and 1 just before the Level gains. A wrapper that writes the mix into its input buffer, then runs the stock meter, changes everything after it: the meters, the gain, the gate and the output. That needs the Input block's meters told apart from every other `0x2390`. Input Sidechain already wraps `0x2390` and arms it from the Input block's `0x2a94` reader, but that arm needs a cable in Input L ([features/gate-sidechain.md](gate-sidechain.md)). Options:
   - (A) a depth-1 writer from the Input blob to its meters, which marks them (Input SC's unbuilt option B);
   - (B) the `0x23a1` members' call order inside the Input block (the first two `0x23a1` calls after the Input block's `0x238e`).

   Either has to share the `0x2390` wrapper with Input SC.
3. **Per-input gates** (asked for as optional): one `0x2720` core per input, before the mix, keyed by its own input. Four cores at about 60 instructions a call cost about 250 instructions a block, and their state and Threshold/Decay need the same level transport as the mixer's rows.
4. **Path B's input.** The preset has an input B (grid entry 10's key 14, its select key 5; [m4/split-routing.md](../m4/split-routing.md)). [hypothesis] If it is its own `0x600000` instance, the Input Mixer gives each path its own 4 → 2 mix, a superset of the requested Split Mixer (2 → 2 per path). Check on the unit: whether the second Input composite runs with a split at the start.

## Split Mixer [hypothesis: not built]

- Path B gets its audio from the split (Y 257, crossover 258, ...) at the split's position, and `splitToLower` must be 1 ([m4/split-routing.md](../m4/split-routing.md)). A 2 × 2 matrix per path at the split is a wrap of the split model's primitive, not found yet. If input B is its own Input block (above), the Input Mixer covers this instead.

## Next steps

1. **On the unit:** `HXtra_io_mix_2.hxf` (every feature, 2 NAM slots, rows `main_l=a_r;main_r=a_l;send_l=a_l:-6,b_l;send_r=a_r:-6,b_r;phones_l=b_l;phones_r=b_r`). Check:
   - the Main L/R swap;
   - path A at -6 dB on the Send jacks with path B (Output B = Send) at 0 dB;
   - the phones carrying only path B, following the knob;
   - Output Mixer Off giving stock;
   - the Volume knob in both Volume Knob Controls settings.
2. **Rows set on the unit.** Codes above 4096 on USB Input Trim could each carry a row index and a level (`X_CTRL` early-returns, as stock does for other pids). The M4 then needs a page that sends them: a custom Mixer page with its own storage (one virtual container holds 6 levels of 4 bits), not one Global Setting per level.
3. **The Input Mixer**, as above, after a unit check of which Input composites run.
