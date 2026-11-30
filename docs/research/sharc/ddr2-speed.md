# DDR2 against internal RAM on the SHARC: what moving code or data out of internal RAM costs

Fork issue #6 (Alo81/hxtra): could time-insensitive work (reverbs, delays, the looper) run from DDR2 to free internal RAM, and is
DDR2's speed consistent enough to plan around? Status tags as in [conventions.md](../conventions.md).

## The question, restated

The SHARC processes audio in blocks of 16 samples, about 150,000 core cycles each ([resource-limits.md](../../resource-limits.md)).
Every block's work must finish inside its block, so slower memory does not add a fixed delay that later code could compensate
for: it costs **cycles**, and a block that runs out of cycles drops audio. "Time-insensitive" in that sense means **run rarely**
(at a parameter change, a model load, a preset load), not "has latency in it". Per-sample code (a reverb's or a delay's inner
loop) runs every block whatever its musical latency, so it pays DDR2's price every block. The *buffers* of delays, reverbs and
the looper are already in DDR2 (they are megabytes; internal RAM is 5 blocks of a few thousand words).

## Measured on the unit [verified on unit, 2026-11-30]

`HX_DDR2_BENCH=1` (branch `ddr2-bench`, `src/sharc/ddr2_bench.asm`; image `HXtra_ddr2_bench_1.hxf`, md5 `8566adea…`, the page5
feature set less `HX_GR`, for room): once a block, at the end of the Output Mixer's X_METER, five timings with EMUCLK (core
cycles), each kept as the least and the most over windows of 256 blocks (85 ms) and shown on the meter strip as numbers. Sampled
over about 30 windows on preset 26C (two paths, a compressor), and on 26A (eight blocks with a plate reverb) and empty presets.

| Test | Least (every window) | Most, typical | Most, worst seen | Per item |
| --- | --- | --- | --- | --- |
| EMUCLK twice (the timer) | 1 | 1 | 1 | |
| 64 adds in internal RAM, with call and return | 73 | 73 | 641 | 1 cycle an instruction (+9 call and return) |
| the same 64 adds in DDR2 (ISA), call and return | 236 | 347..363 | 936 | **3.5 cycles an instruction** at best, about 5.5 typical worst |
| 64 sequential core reads of DDR2 data | 187 | 297..333 | 863 | **2.9 cycles a word** at best, about 5 typical worst |
| 64 core reads of DDR2 data 129 words apart | 1712 | 2300..2420 | 2894 | **27 cycles a word** at best, about 37 typical worst |

- **The least is exact and repeatable**: every window of every preset gave the same 73, 236, 187 and 1712.
- **The most** is about 1.5 times the least in most windows. Spikes of about +565 cycles hit the internal test too (73 -> 638..641,
  and 173 at times), so they are interrupts landing inside the timed span, not DDR2. The reverb preset (26A) did not move the
  DDR2 figures past what the others showed.
- Scattered reads match the earlier estimate from NAM's meter (20..25 cycles a word, [KIT_NAM_A2_FULL.md](../KIT_NAM_A2_FULL.md)).

## What that means for moving things out of internal RAM

- **Per-sample code: no.** From DDR2 it runs 3.5 to 5.5 times slower. A block that costs 5% would cost 17..28%, and the M4's
  admission check (declared costs in Table 1) would not know. Moving a stock reverb's or delay's process code would need its
  declared cost raised to match (possible: the costs are a table the build can patch), which means fewer such blocks per preset.
  Not worth it for the common models; maybe for a rarely used heavy one, if its internal room is wanted for something better.
- **Code that runs once a block or less: yes.** 30 instructions once a block cost about 75 more cycles from DDR2 (0.05%).
  Control functions already run from DDR2 for every HXtra DSP feature (426 words saved, [resource-limits.md](../../resource-limits.md)).
- **Data read per sample: internal.** Sequential DDR2 reads (2.9 a word) are fine for once-a-block tables; scattered reads (27) are
  not.

## Candidates, by words freed for the cost

1. **NAM's cold code to DDR2** [hypothesis: not built]: 309 instructions (about 464 words) at the top of Block 3
   (`tools/sharc/nam_multi_kernel.asm`, `.section pm COLD_PM`): a slot's first call (`m_init`), a model's load (`ld_model`,
   chunked over blocks), and the no-model paths (`n_none`, `n_zero`, `m_pass`). It never runs in a block that plays a model. From
   DDR2, a load's chunks would take about 3.5 times their instructions (the DDR2 reads they make are the same either way), so the
   chunk size may need to come down so a loading block stays inside its budget, and the no-model pass-through costs about 3.5
   times its little work. Gain: Block 3's room beside 3 NAM slots goes from 512 to about 976 words, enough for the Metronome and
   the FX Loop gate beside a third slot, or the Output Mixer's growth.
2. **The GR meter's frame scan, gone** [verified on unit for the meters, 2026-11-30]: the I/O mixer's meters write their frame words
   straight into the stock send code's two buffers (`DM(0xc4cc5) + k * DM(0xc4cc7)`, [m4/dsp-link.md](../m4/dsp-link.md)), and the
   M4 reads them. `frame_probe.asm` instead scans internal RAM and DDR2 for frames (`fp_scan`: 256 words a block for the first
   2.3 s, and its list of up to 16 frames). Writing to the two buffers instead drops the scan's code and data from Block 3 and its
   cycles from every block of the first seconds. Small in words (tens), but it also removes the issue #84 kind of risk at boot.
3. **Once-a-block parts of our own features to DDR2**: X_METER's frame write (about 30 instructions), the Output Mixer's level
   ramps set-up, the GR window bookkeeping. Tens of words each, at about 75 cycles a block each.
4. **Stock primitives no model uses** (`UNUSED_SHARC_PRIMS`, about 390 instructions in about 20 pieces, [resource-limits.md](../../resource-limits.md)):
   reclaim their internal code. Already listed; scattered pieces, so only useful for small features.
5. **Per-preset overlays** (copy only the primitives a preset uses into internal RAM at its load) [hypothesis]: the largest gain in
   principle, since stock code fills Blocks 0 and 1 for every model while a preset uses a handful. But stock code calls absolute
   addresses, so each primitive would need relocating, and the load path is not mapped. Not recommended now.

## Next

- Build candidate 1 behind its own flag, check a model load's worst block with the DSP meter, and listen for a glitch at load.
- Candidate 2 when the GR meter is next touched.
- If a stock model's code is ever moved, raise its Table 1 cost by the measured factor (3.5..5.5).
