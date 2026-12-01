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

### Loops from DDR2: the instruction cache [verified on unit, 2026-11-30, `HXtra_ddr2_bench_2.hxf`, md5 `286c4be3…`]

The ADSP-214xx's 32-entry, 2-way conflict cache works as an **instruction cache for code fetched from external memory**
(ADSP-214xx HWR rev 1.1, 4-22..4-25; MODE2 bit 4 CADIS and bit 6 EXTCADIS turn it off). A loop's body is fetched from DDR2 on its
first pass and comes from the cache after, at internal speed, as long as it fits. The second bench, ten windows on 26C:

| Test (each a call and return) | Least | Most, typical | Per instruction |
| --- | --- | --- | --- |
| DO loop in DDR2, 64 passes of 4 adds (256 run) | 336 | 452..459 (925..2691 at times) | **1.3**: the body's 4 fetches once, then cached |
| the same loop in internal RAM | 267 | | 1.0 (+11) |
| 64 adds in a row in DDR2 | 228..229 | 339..355 | 3.4 |
| DO loop in DDR2, 8 passes of 40 adds (320 run) | 1284 | 1536..2006 (3216 once) | **4.0**: the body is more than 32 entries, every pass misses |

MODE2 read `0x42000020` in every window: CADIS and EXTCADIS clear (the cache on for external code), TIMEN set.

So the cost of code in DDR2 is about **3.5 cycles for each instruction fetched once in a call** (straight code, and a loop
body's first pass), and **1 cycle a pass after that for a loop body of at most 32 instructions** (fewer if two parts of the body
fall in the same set: the sets are by address bits 3..0, two ways each). A loop body over 32 instructions gets nothing from the
cache and costs about 4 a pass.

## What that means for moving things out of internal RAM

- **Per-sample code: it depends on its shape.** Straight code, or loops with bodies over 32 instructions, runs 3.5 to 4 times
  slower from DDR2 (5.5 in a busy window): a block that costs 5% would cost 17..28%, and the M4's admission check (declared costs
  in Table 1) would not know. But a primitive that runs a loop of up to 32 instructions over its 16 samples pays only for fetching
  its code once a call: a 30-instruction body over 16 samples is 480 cycles internal and about 480 + 30 x 2.5 + its straight code
  x 2.5 from DDR2, around +20%. Which stock primitives have that shape needs their process code read (`visa_dis.py`); their
  declared costs would still need raising by their own factor (the costs are a table the build can patch).
- **Code that runs once a block or less: yes.** 30 instructions once a block cost about 75 more cycles from DDR2 (0.05%).
  Control functions already run from DDR2 for every HXtra DSP feature (426 words saved, [resource-limits.md](../../resource-limits.md)).
- **Data read per sample: internal.** Sequential DDR2 reads (2.9 a word) are fine for once-a-block tables; scattered reads (27) are
  not.

## Where internal RAM goes [verified offline, 2026-11-30: Entry 2's LDR blocks and registry, `tools/sharc/prim_usage.py` and `prim_rank.py`]

| What | Words | Notes |
| --- | --- | --- |
| ISA code (tag 5), `0x8c100..0x8ee96` | 17,452 | 11,635 instructions; the primitives' process entries are 171 distinct routines, 7,335 instructions (11,002 words) |
| VISA code in internal RAM (tag 3), short-word `0x13ac4a..0x183138` | 32,600 | 65,200 parcels in 23 blocks: compiled C (the link's send callback `0x173d12` is here, and 3 primitives' process code, among them the loopers' `0x182d07`, 801 parcels) |
| internal data with initial values (tag 4) | 4,325 | zero-filled data and the heaps not counted |
| VISA code in DDR2 (tag 10), `0x300000..0x30d06f` | 26,669 | already out of internal RAM: the control functions, and 88 registry primitives' process code that no model uses |

- 194 of the 282 registry primitives run internal process code; 108 primitives no model uses, 20 of them with internal code
  (about 519 instructions estimated).
- Code that a single model alone uses: 1,845 instructions estimated over 25 models, the most the Looper's 801 parcels (about 400
  words; the Looper Stereo and the app's looper harness share it), Industrial Fuzz 182 instructions, HX Room 179.
- **Most of the internal code is the 32,600 words of compiled C**, not the primitives. How much of it runs every block (the
  graph's executor, the primitives' C helpers, the link's interrupts) and how much only at boot, a preset load or a parameter
  change is not known yet.

### Hot and cold, a first split [verified offline, 2026-11-30: `tools/sharc/hotcold.py`, reachability over `visa_dis.py`'s disassembly]

Following direct jumps, calls, CJUMPs and DO loop ends from the registry's 218 distinct process pointers (word 5 of each row,
the per-block work) and, separately, from its other 498 pointers (control and set-up functions):

| Internal code (50,169 words: 11,670 ISA instructions, 65,329 VISA parcels) | Words |
| --- | --- |
| reached from process code: **hot** | 15,595 (6,799 ISA, 10,794 parcels) |
| reached only from control and set-up code: **cold** | 1,380 (226 ISA, 2,082 parcels) |
| reached from neither: the framework (graph executor, interrupts, link, boot, preset load), not followed | about 33,200 |

- Indirect calls are not followed, so some code reached from process code by a function pointer is counted under "neither", and
  a cold function may also be called from the framework every block. Either way a wrong call costs DSP time, never correctness:
  code moved to DDR2 still runs.
- So about **1,400 words of control-only code, plus the unused primitives' ~780, could move to DDR2 at no cost a block**: about
  2,100 words, four times Block 3's room beside 3 NAM slots. The framework's 33,000 words hold the rest; splitting them needs its
  entries (the block interrupt and the executor that calls each process pointer, the boot path, the preset load).

### With the interrupt vectors [verified offline, 2026-11-30]

The interrupt vector table is the LDR's final block (tag 0, 384 words: 256 instructions at `0x8c000`; `visa_dis.parse_entry2`
stops before it). Reset jumps to `0x8ea4f`; seven vectors to handlers at `0x8ca98`, `0x8caba`, `0x8cacb`, `0x8cadc`, `0x8caed`,
`0x8cafe`, `0x8cb0f`; five go through a dispatcher at `0x8ea53` (`PUSH STS; JUMP 0x8ea53 (DB); DM(0xc75ec) = R2; R2 = handler`)
with VISA handlers `0x17602e`, `0x175f93` (twice), `0x17ab0a`, `0x1762cf`; one to `0x8ed2e`. Walking again with those as roots:

| Reached from | Words |
| --- | --- |
| process code or an interrupt handler: hot | 16,770 |
| reset only (boot and the background loop) | 2,195 |
| control and set-up pointers only | 1,380 |
| none of them (reached through function pointers only) | about 29,800 |

So directly reachable cold code is about 3,600 words (reset-only plus control-only), and the unused primitives add ~780. Most of
the internal code is reached only through indirect calls (`CALL (M,I)`, `JUMP (M,I)`), which the walk does not follow: resolving
those (the C function-pointer tables in DM, which `tag 4` data holds) is the next step before a full hot/cold map.

### Corrected split: PC-relative branches and function pointers [verified offline, 2026-11-30: `tools/sharc/hotcold.py`]

The two tables above missed VISA's PC-relative branches (`JUMP (PC, x)`, most of the compiled C's control flow) and treated
them as dead ends; read them as superseded. With those followed, the vector table's roots, and every code address that reached
code loads as a constant (a function pointer) followed to a fixpoint:

| Reached from | Words |
| --- | --- |
| process code or an interrupt handler: **hot** | 26,209 |
| reset (boot, the background loop), not hot | 15,330 |
| control and set-up pointers only | 2,926 |
| only from the 320 code addresses stored in initialised data (tables whose users are not known) | 7,429 |
| (overlaps make these sum past the 50,169 total) | |

- **Safe cold**: reached from reset or control code, and from no hot root and no data-table pointer: **11,467 words** (2,249 ISA
  instructions, 16,188 VISA parcels). The largest runs: `0x16f820..0x1703be`, `0x16e383..0x16ec81`, `0x1738ec..0x1740e4`,
  `0x174bbd..0x174fb5`, `0x173508..0x173818`, `0x1729d5..0x172ca0`, the ISA FFT-like kernels `0x8c7c3..0x8ca80` (called by
  CJUMP from `0x16e7f7`, `0x16e95c`, `0x16ec36`).
- "Safe" is a static bound, not proof: an indirect call (`CALL (M,I)`, `CJUMP (M,I)`; 25 sites in hot code, 41 in reset code)
  through a pointer built at run time or kept on the heap can still reach any of it every block. A wrong guess costs DSP time
  (about 3.5 cycles an instruction instead of 1), never correctness.
- Block 3's free room beside 3 NAM slots is about 500 words, so even a quarter of the safe-cold set is several times that.

### How to confirm on the unit (needs a RAM run)

1. **Hit counters**: in a test image, put a one-instruction trampoline at the entry of each large safe-cold run (a jump to a
   stub in the patch area that increments a DM counter and jumps back), and write the counters to bench frame words 230..239
   like the DDR2 bench. Play audio, change presets, turn knobs; a function whose counter rises with blocks rather than with
   control events is hot.
2. **Move one**: copy the biggest confirmed-cold run to DDR2 (tag 10 space past `0x30d06f`), rewrite its absolute CJUMP callers
   and its absolute references, and fill the old range with the patch's own code. Check preset-load time and the bench cycles.

### Counted on the unit: the safe-cold set is not all cold [verified on unit, 2026-11-30, `HXtra_cold_1` (md5 `7a445242…`)]

`tools/sharc/cold_count.py` puts a counter at ten stock entries the static split calls safe-cold (each one's prologue, a
3-parcel `MODIFY(I7,-n)`, moved into a stub in Block 3 that counts and jumps back; checked against the built image: only those
30 parcels differ from the normal image). The strip's bench numbers show the counts. The counters run from before the DSP's
own start-up.

| Entry | Static reach (words) | Idle, knob turns, a reload of "Mix" | Over the user's 72 presets |
| --- | --- | --- | --- |
| `0x1729d5`, `0x16f9c2`, `0x16e912`, `0x16eafa`, `0x16f820`, `0x17355a` | 4,252 (the first) | 0 | about 400 a second while preset 66 "Deway" or 69 "Dooku" is loaded, 0 otherwise |
| `0x16e7b1`, `0x16e509` (call the ISA FFT kernels) | 734, 1,368 | 0 | the same, in some of those presets |
| `0x173a7f` | 199 | 1 (start-up) | 1 |
| `0x175961` | 168 | about 160 a second | the same: background (`0x1766f7`, reached from reset) |

- Preset 66's first block is preset ID 575, **Poly Wham** (`L6SPB_PolyWham`, DSP cost 4000): the **polyphonic pitch
  engine**, frame-based (about every 8th block), reached from its process code only through function pointers, so the
  static walk called it cold. Its code: **5,553 words** of internal code (1,266 ISA instructions with the FFT kernels, 7,308
  VISA parcels), 4,816 of them in the safe-cold set.
- So "safe cold" holds model-specific hot code. Moving the Poly engine to DDR2 would slow the Poly models (already the
  costliest, 4000) by up to 3.5x in that code; dropping the Poly models from an image would free the 5,553 words outright.
- What is left of the safe-cold set: **6,651 words**, not yet counted. Next round: ten more entries from it, over every
  preset and the tuner, looper and snapshot paths.

### Round 2: 24 entries, and where they run [verified on unit, 2026-11-30, `HXtra_cold_3` (md5 `7f16f65e…`)]

Every safe-cold entry with a one-instruction prologue (22, covering 1,450 of the 6,651 words left), plus Poly's two and the
background one. The stubs (in DDR2) set bits per entry: called at all, called 256 times or more, and called inside a block's
graph, which is flagged from the input readers (`io_mix.asm` `xi_mix`) to `X_METER` at the phones' writer. They also count
blocks and the calls inside and outside a graph.

- **Blocks: about 3,000 a second** (48 kHz, 16 samples), which checks the counter.
- **The graph runs outside any interrupt.** A first try (`HXtra_cold_2`) used IMASKP and LRPTL's mask pointers to tell
  interrupt code apart. Both read 0 in the graph itself.
- **Inside a block's graph:** only `0x17493e`, about 190 a second.
- **Outside it: about 1,850 calls a second at idle.** `0x175961` makes 165 of them; the rest come from the other "busy"
  entries below. The **Poly engine also runs outside the graph** (about 400 a second each for `0x1729d5` and `0x16e7b1`). (Round 3
  below shows Deway still leaves 21% idle, so its USB timeouts aren't from running out of time overall.)

| Over boot, idle, knob turns and "Deway" | Entries | Code they reach (words) |
| --- | --- | --- |
| 256 calls or more | `0x175961 0x1741c7 0x1744db 0x17493e 0x174a41 0x174b2f 0x175bad 0x175cb3 0x175cfe 0x178ade 0x178b59` (+ Poly's two) | 1,209 (Poly's excluded) |
| called, fewer than 256 | `0x17379f 0x173925 0x173a7f 0x174073 0x1740c9 0x174197 0x174c4d 0x175dcb 0x17615a` (`0x173925` only with Poly) | 824 not shared with the busy ones |
| never | `0x178c43 0x178cde` | 48 |

**What this means for #6**

- The static "reset only" class is the DSP's background loop. That loop runs all the time, so it isn't cold. It is only
  off the block deadline.
- A truer split for DDR2 is **deadline code** (inside the graph, or the interrupts) versus **background code** (outside
  them). Background code in DDR2 costs no audio headroom. Its cost is background time, which is what is left after the
  blocks: preset loads, control and USB answers get slower. This is worst under a heavy preset, as "Deway" shows.
- Truly cold code confirmed so far is small: **about 870 words** (rare plus never). 5,200 safe-cold words remain uncounted
  (entries whose prologue isn't a single `MODIFY`, or reached only by calls inside the counted code).

### Round 3: where a block's time goes, preset by preset [verified on unit, 2026-11-30, `HXtra_idle_2` (md5 `09c5c4e1…`)]

**The DSP's top level.** Reset (`0x8ea4f`) runs set-up and then `main`'s loop at `0x1736c3`, which only idles:

```
0x173780 R0 = 0x4c4b40              // 5,000,000
0x173783 R1 = EMUCLK
0x173787 R0 = R0 - 1
0x173788 IF GT JUMP 0x173787        // the spin
0x17378b R0 = EMUCLK ... R1 = R0 - R1
0x173793 R0 = 0x4f32d05d            // 3.0e9
0x173796 CALL 0x8cca0               // a float divide: 3.0e9 / cycles
0x173799 DM(0xc2fd5) = R0           // the idle figure (KIT_UNIT_MEASUREMENTS.md: 100 = all idle)
```

So everything else runs from interrupts. The block graph and the background work run as tasks started from the vector
table's dispatcher (`0x8ea53`). IMASKP reads 0 inside the graph (round 2): the dispatcher leaves interrupt level before it
runs them. **Spare time is what that loop gets, and the stock firmware already measures it.**

`src/sharc/idle_bench.asm` (`HX_DDR2_BENCH=1 HX_BENCH_ASM=src/sharc/idle_bench.asm`) shows three figures for every block,
each as the least, the most and the latest over a window of 4,096 blocks:
- **idle:** that word;
- **graph:** cycles from the first input reader call (`X_GSTART`, from `io_mix.asm` `xi_mix`) to `X_METER` at the
  phones' writer;
- **block period:** cycles between `X_METER` calls.

The rest of the block, 100% less idle and graph, is the interrupts and the background work. `tools/unit/idlerun.sh` loaded
each of the user's 72 presets and read the strip. A block is 147,000..153,000 cycles, 150,000 on average. The
figures held steady within a preset: idle's least and latest differ by less than a point.

| Over 73 presets | Least | Median | Most |
| --- | --- | --- | --- |
| idle | 4.4% ("Supro JC Dual") | 20.0% | 73.9% ("Sub Stan") |
| block graph, mean | 18.9% | 70.4% | 87.7% ("Supro JC Dual") |
| interrupts and background | 6.6% | **7.7%** | 37.4% ("Thumpa") |

- **The background is small and steady:** 6.6..10.4% (10,000..15,600 cycles a block) in 65 of the 73 presets, whatever the
  graph's size. That is the framework's own work (the link to the M4, the control path, the busy entries of round 2) plus
  the interrupt handlers.
- **Eight presets carry 31..37%:** "Thumpa" (2), "Cyc", "B", "Deway", "Dooku", "buke" and "BASS". In Deway and Dooku that is
  the Poly engine (round 1). The other six never ran the Poly entries in round 1, so some other model runs a large
  background task, about 35,000..45,000 cycles a block more than the others. Which model, and whether its work could move, is open.
- **Idle runs low.** 12 presets leave under 10%, 4 under 6%. The graph, not the background, uses the time in those.
- **Deway leaves 21% idle**, so its USB timeouts are not a lack of time overall. They are more likely the order the tasks
  run in (the Poly engine's work ahead of the USB answers) or its bursts (a frame about every 8th block). Not checked.

**What this means for #6**

- **The background can't take slower code at scale.** Moving busy background code to DDR2 makes it 3.5..4 times slower.
  At the 7.7% median (interrupts included, so an upper bound), all of it moved would cost up to 20..23% more of the block, more than the idle left in 46 of the user's
  73 presets. Then the background would run late: preset loads, control and USB answers.
- **Only rarely-run code is a fair trade:** start-up, preset loads, parameter changes. That is the ~870 confirmed-cold words,
  plus whatever the uncounted 5,200 hold.
- **The graph is where both the time and most of the code are** (a median of 70% of the block). Code there only moves at a
  cycle cost the M4's cost table must be told about (candidate 5 below). A heavy preset's idle (4..10%) bounds how much
  can be added.
- **The idle figure is a ready gauge for any DSP change.** Read it before and after with `idle_bench.asm`, or from DM
  `0xc2fd5` directly, over the same presets.

**Next.** (item 1 was round 4, below)

1. ~~Count the remaining 5,200 safe-cold words.~~ Round 4.
2. Trial-move the ~870 confirmed-cold words; check boot, preset loads and the control paths, and that idle doesn't move.
3. Find the background task in the six non-Poly heavy presets (counters on the background's busy entries, preset by
   preset).
4. Deway's USB timeouts: the scheduler's task priorities (the dispatcher at `0x8ea53` and its handlers).

### Round 4: the rest of the safe-cold set, counted [verified on unit, 2026-11-30, `HXtra_entry_1` (md5 `afdd03be…`)]

**A stricter static set first.** `hotcold.py` follows every loaded constant that falls in code as a function pointer. In VISA
code most of them aren't: a number that lands mid-instruction or in data decodes as junk, such as runs of
`F0 = F0 * F7, F14 = F11 + F15, …` or `LEFTZ`, and its "reach" overlaps real code. Round 4 follows a constant only when it is
ISA (one address per instruction), an instruction start reached some other way, or the compiled C's prologue
(`MODIFY(I7, -n)`), and its walk decodes cleanly. That rejects 689 of 946 constants:

| Reached from (strict) | Words |
| --- | --- |
| process code or an interrupt handler: hot | 25,232 |
| reset, not hot | 5,693 |
| control and set-up only | 3,398 |
| data-table pointers only | 1,402 |
| safe cold | 7,217 |
| ... less Poly's reach (120) and rounds 1-2's 24 entries (1,260): **uncounted** | **5,835** (1,107 ISA instructions, 8,351 VISA parcels) |

(The earlier 5,200 was the loose set's remainder. The strict rule removes junk, and also moves code whose only "table" reach
was a junk pointer into the safe set.)

**What could be hooked.** 106 entries cover the 5,835 words, each counted for its own body: the code it reaches without
passing another entry.
- **Start-up, 532 words:** everything reset's `CALL 0x8c181` reaches. It runs once, before `main`. Cold by structure, and
  not hooked: it may run before DDR2 code can.
- **Not movable, 87 words:** 13 entries whose first instruction is a delayed branch (`CJUMP … (DB)`, an epilogue's
  `JUMP (M14,I12) (DB)`) or `RFRAME`.
- **Left out:** `0x8c139` (33 words), which writes SYSCTL.
- **Hooked:** 73 entries, 5,072 words. About 200 words sit under none of them.

**The counters.** `tools/sharc/entry_count.py` generalises `cold_count.py`:
- **Any movable first instruction:** each hook moves the entry's first instruction (or first two, until a 48-bit `JUMP`
  fits) into a 4-instruction stub in DDR2: `CALL ec_hit`, the moved instruction(s) re-assembled as 48-bit and checked to
  decode back to the same text, then a `JUMP` back. A plain `CALL` is made absolute.
- **Nothing assumed free:** `ec_hit` finds the entry from its return address (`PCSTK`), pushes the status, masks interrupts
  and SIMD, and saves what it uses in fixed words, so it works in hand-written assembly and the 48-bit library code too.
- **Size:** 25-instruction stubs put Entry 2 over its 512 KiB partition, which `hxf_ram.py` refuses as well. With 4 per
  stub it fits once the FX Loop gate is left out of this image.
- **Display:** frame words 230..239 hold three 32-bit masks (called since boot, called inside a block's graph, and busy:
  16 or more calls in the last 4,096-block window, about 12 a second) and the window count. `entry_count.py --read` decodes
  `stripread.py bench`.
- **Checked against the built image:** each hook is a `JUMP` to its stub, the stubs sit at a stride of 4, and no other stock
  code changed.

**Results** (boot, idle on "Mix", then each of the user's 72 presets with two readings each, 146 in all):

| Class | Entries | Words |
| --- | --- | --- |
| never called | 9 | 856, all 48-bit ISA (571 instructions): `0x8c46b 0x8c46c 0x8c4d1 0x8c51b 0x8c586 0x8c59e 0x8dddf 0x8e29f 0x8e3c7` |
| called (at boot, or a preset load), never busy | 46 | 2,439 (140 ISA instructions, 4,458 VISA parcels) |
| busy, outside the graph | 14 | 1,063 |
| busy, and called inside a block's graph | 4 | 714: `0x173d12` (the link's send callback), `0x173b1d`, `0x17537d`, `0x174112` |

- **A third of the "safe cold" code checked runs all the time** (1,777 of 5,072 words). These are callbacks reached through
  function pointers, which the static walk can't see. The static class is only a list of candidates.
- **Preset loads woke only three entries** (`0x16ec5e`, `0x16ead6`, `0x178c7b`). Everything else that ran had already run
  at boot.
- **The busy set was the same in every preset.** `0x178459` was the only one to drop out (presets 1, 7, 12, 67, 68).
- **The never-called ISA routines** look like run-time library code (exponent and mantissa work: `FEXT … BY 20:11`,
  `MR2F`). Some model outside the user's presets may still use them.
- **The tuner and snapshots wake nothing new.** The tuner was opened both ways the user does (Action + Page Right, and MIDI
  CC 68), with no input signal; snapshots were switched 1 > 2 > 3 > 1 by CC 69. The masks stayed as they were: no new
  entry called, the same busy set.
- **Nor does the looper.** A 1 Switch Looper added to "Mix" was driven by the stock CCs: on (67), record (60), play
  (61), overdub (60), undo (63), stop (61), off (67). The masks stayed as they were. Its DSP work is a primitive's process
  code, which the static split already counts as hot.
- **Not tested:** the tuner with a signal, knob turns on a block, MIDI beyond CCs 60..68.

**What it means for #6.** Code that never runs after boot, as far as tested:
- 856 words never called;
- 532 words of start-up;
- ~870 words from rounds 1-2;
- **about 2,260 in all.**

Another **2,439 words run only at boot or on a preset load.** In DDR2 those would cost boot and load time (up to 3.5..4x in
that code), never audio time. Together that is several times Block 3's ~500 free words, enough for a trial move.

### Round 5: a trial move [verified on unit, 2026-11-30, `HXtra_move_1` (md5 `72ac76d5…`), reference `HXtra_ref_1` (md5 `159f0d43…`)]

**What moves.** Of round 4's never-called code, one contiguous run, `0x8c462..0x8c5b1`: 336 48-bit instructions (504 words),
double-precision run-time routines (exponent and mantissa work). It starts after a delayed jump's two slots and ends on an
`RTS (DB)` and its slots, so nothing falls into or out of it. The other three never-called routines (`0x8dddf`, `0x8e29f`,
`0x8e3c7`) are float loops reached through pointers that some model may run in audio time; they stay.

**Every reference.** A sweep of all of Entry 2, reachable or not (every ISA word, every VISA instruction, every data word), finds
245 references, all 48-bit `CALL (PC, …) (DB)` or `CJUMP … (DB)` in the stock DDR2 control code (0x600021..0x611c5a), to five
entries: `0x8c46b` 4, `0x8c46c` 100, `0x8c4d1` 132, `0x8c51b` 3, `0x8c59e` 6. Nothing in internal code or data names the run.
Statically only one primitive reaches a call site: 0x836's control function, which only the **Grammatico GSG** (amp 778, preamp
779) uses. That matches round 4: none of the user's presets has it. (An earlier reverse walk said nearly everything could
reach the run; it had followed a type-ID range check, `R2 = 0x600000`, as a code pointer, and run on past an unconditional
delayed jump's slots.)

**The image** (`tools/sharc/move_cold.py`, a test image only; `//@@MOVE` in the bench file):
- **The copy:** the run's words, copied as they are to DDR2 (here 0x218a23, behind a NOP that keeps the LDR block even).
  PC-relative branches, `DO` loops and `RTS` move unchanged; the two absolute `JUMP`s inside it get the new address. Each
  copied instruction is checked to disassemble as the old text with addresses inside the run moved.
- **The sites:** all 245 re-aimed (24-bit field only) at a counting stub per entry in DDR2 (`CALL ms_cnt`, `JUMP` to the copy).
- **The old run:** every address holds `CALL ms_trap`. A stray entry is counted, its address kept (first and last), and it goes
  on at the same instruction of the copy (`PCSTK` set, then `RTS`). A reference the sweep missed shows up instead of crashing.
- **Readout:** frame words 230..239, `stripread.py bench | move_cold.py --read`: windows, strays, first and last stray
  address, calls through each stub, and the copy's address.
- **Checked against the built image:** the old run is all `CALL ms_trap`; the copy matches word for word; every site decodes
  to its old text aimed at its stub; the stubs jump to the right copy addresses; no other internal ISA word differs from stock.
- **Size:** Entry 2 was 8 KB over its 512 KiB with NAM's two slots, so this image has `HX_NAM_SLOTS=0`.

**On the unit** (RAM runs; counters read off the meter strip, a footswitch's hold set to Meters):

| Step | Strays | Calls through the stubs (`0x8c4d1` / `0x8c51b` / `0x8c59e`) |
| --- | --- | --- |
| boot, 147 windows | 0 | 0 |
| nine test presets (thru, both Poly, both loopers, delays and reverb, loop/gate/comp, A/B split) | 0 | 0 |
| `gsg` loaded (Grammatico GSG amp and preamp) | 0 | 272 / 34 / 102 |
| GSG Drive, Bass, Mid turned | 0 | +32 / +4 / +12 |
| the user's 72 presets, two readings each (144) | 0 | no change |
| tuner (Action + Page Right, CC 68), snapshots (CC 69), 1 Switch Looper CCs 67/60/61/63 | 0 | no change |

- **The moved code runs from DDR2, and only where the static walk said:** the GSG's loads and knob turns, nothing else.
  `0x8c46b` and `0x8c46c` were never called.
- **Nothing entered the old run** in 1,300 windows (about 30 minutes) of boot, loads and control paths.
- **The GSG sounds the same.** A 220 Hz sine at -20 dBFS into USB 5 (Input block on USB 5/6), USB 1/2 recorded: on both
  images peak -34.25 dBFS, RMS -37.55..-37.57, harmonics 1..10 at -34.6, -62.7, -67.6, -73.4, -76.6, -86.9, -89.5, -90.7,
  -101.6, -94.3 dB, the same to 0.1 dB, run for run (`study/tone56.py`). Through an empty preset the tone comes back at
  -20.00 on both.
- **Audio on this PC:** WDM-KS only. MME and DirectSound recorded a flat 1 LSB from the Stomp while WDM-KS worked.

**What it means.** A run of internal code can move to DDR2 with every reference re-aimed, and the unit does not notice: the 504
words at `0x8c462` are free in this image (here they hold the trap). A real move drops the trap and the counters and hands the
words to Block 0's free space. The other ~1,750 never-run-after-boot words are mostly VISA (rounds 1-2) and start-up code;
VISA code would have to be re-encoded as ISA to run from DDR2, or moved within VISA's own DDR2 space.

### Round 6: the move as a build option [verified on unit, 2026-11-30, `HXtra_cold_move_1` (md5 `6259fabd…`), reference `HXtra_cold_ref_1` (md5 `decab7e3…`)]

`HX_COLD_MOVE=1` (`tools/patch_coldmove.py`, a build step before the DSP features) makes round 5's move without the trap or
the counters:

- **The copy** goes to the top of the DDR2 code room (`block3.COLD_DDR2`, `0x21a95a`); the features' DDR2 control code packs
  under it, and `block3.ctrl_place` stops a build where the two would meet.
- **The 245 sites** are rewritten inside the stock DDR2 blocks that load them (`write_in_place`): no new blocks.
- **The run is cut out of its stock LDR block** (`cut_pm`: the tag-5 block at `0x8c2c1`, 5,052 instructions, split in two at
  even counts, so one stock word stays loaded at each end). The copy's 2,028 bytes less the cut leave the move costing Entry 2
  **24 bytes** on stock, 36 in the full build (524,056 bytes against 524,020 without the move: the GR code's block takes one
  more header). That matters more than the internal words: the full feature set (`build_img2.sh`'s) has 268 bytes of Entry 2
  left without the move, 232 with it, and a first version that kept the dead run in Entry 2 was 1,760 bytes over 512 KiB.
- **`tools/block3.py`** puts the largest feature code that fits into the freed words (B0, 336 instructions), and only its data
  in Block 3: with the GR meter on, its 289 instructions go to `0x8c462`, and its Block 3 cost drops from 585 words to 150.
  So the GR meter now fits beside 3 NAM slots, alone or with the Metronome. `block3.inject` refuses Block 0 code in an image
  without the move.
- **`expand_sharc_blob0_buffer`** (both copies) used to patch fixed word indexes in Entry 2; the cut shifts them, so it now finds
  its words by the VISA addresses they load (`_visa_word_index`; same indexes on stock).

**On the unit**, the full feature set at 2 NAM slots, with and without the move (RAM runs):
- All 14 test presets (now with `comps`: Deluxe, Kinky and LA Studio, one per core the GR meter wraps, meters on) load and read
  back exactly; all 72 of the user's presets load and the unit answers after each.
- **The tone fingerprints are the same on both images** (`study/cold_tone.sh`, -20 and -6 dBFS at 220 Hz into USB 5): thru
  -20.00 / -6.00; GSG peak -34.26 / -34.25, RMS -37.59 both, harmonics identical to 0.1 dB, also after Drive, Bass and Mid
  turns, which run the moved code; the three compressors -16.99 / -16.89 peak, RMS -20.62 / -20.50 on both, harmonics above the
  noise floor within 0.4 dB.
- The GR meter draws the same bar on both, and the DSP readout is the same (13/75), so the GR code runs from Block 0 at the same
  cost.

**Still open:** the 46 instructions left in B0 (too small for any feature's code; the FX Loop gate's 73 would fit if the GR
meter is off, which `b0_place` already does); a web-page switch once the move has been on the unit for longer.

### Round 7: the heavy presets' background is the Poly engine [verified on unit, 2026-11-30, `HXtra_idle_3`, `HXtra_peek_1` (md5 `adce1ff9…`), `HXtra_polyskip_1` (md5 `5ede3675…`), `HXtra_polylog_1`]

Round 3 found eight of the user's presets with 31..37% "background" (idle time lost outside the block graph) against 7% for an
empty preset. Dumping them (`study/heavy/`) and counting models, Poly Capo (`L6SPB_PolyDowntune`) is in five of the eight and Poly
Wham in three; none of the 65 light presets has a Poly model.

- **Test presets** (`tools/unit/testpresets.py`): `poly` (Poly Wham), `poly_pitch`, `poly_downtune`, and the same bypassed
  (`poly_off`, `poly_downtune_off`). Idle bench (`idle_bench.asm`): empty preset idle 77.8%, graph 15.1%, background 7.1%; Poly
  Wham or Pitch idle 46.2%, graph 19.4%, background **34.3%**; Poly Capo 49.3% / 19.4% / 31.3%; **bypassed, exactly the same**.
  So the cost is about 4 points in the graph and 27 in the background, whether the block is on or not.
- **The engine is one primitive**, `0x9c4e`, serving nine models: Poly Wham, Pitch, Capo, Detune (`PolyChorus`), Bass Wham,
  12-string (`L6SPB_12String`), Infinite Sustain, Poly Sustain (`VIC_DelayPolySustain`) and 12-String
  (`VIC_PitchTwelveStringMono`) (`tests/test_poly_idle.py` checks the list against the stock blobs). Its registry process
  address `0x8ea31` is a thunk: `CALL 0x8cbf6` (the C-entry helper: R4 = I1, R8 = I2, R12 = DM(2, I3)), then `CJUMP 0x17b118`,
  which saves the I/O pointers into the state (`DM(R12)`), copies 16 input samples, and calls `0x172263(state)`.
- **`0x172263`** stores its state pointer at DM `0xc23ae` on every call (which is how `tools/sharc/peek_bench.py` finds it), does
  the per-sample work, and keeps a countdown at state word `0x198`: at 0 it copies 0x40 words to DM `0xe0de6`, sets DM `0xc4d1a`,
  posts a task with `0x12c13f(0xc4d15)` and reloads the countdown from word `4` less 1; otherwise it counts down. Read live
  (`peek_bench`): word 4 is 8, so a frame every 8 blocks; word `0x196` is 8 and word 7 is 64 (the ring the input goes into);
  the call count (word `0x1ef`) rises by about 3,000 a second whether the block is on or bypassed; mode word `0x1b` is 0, so the
  engine's own fade paths are unused.
- **The posted task is the background.** `HXtra_polyskip_1` points `0x9c4e`'s registry entry at a stub that writes 16 zeros
  and returns: with Poly Wham or Capo loaded, idle 76.5%, graph 16.4%, background **7.0%**, against 77.8 / 15.1 / 7.1 empty.
  The 1.3 points left in the graph are the block's framework (its slot's smoothers and mixers), not the engine.
- **Bypass never reaches the engine.** `HXtra_polylog_1` wraps the control function (`0x61632a`, which dispatches pids 0..0x1c to
  `0x606c1e`) with a logger: a load sends pids 4 and 5 (and the rest), but a knob-press bypass and re-enable send nothing. The
  M4's bypass (`0x28e045a0` -> `0x28e06b4c` -> `0x28dfc0b4`) sets bit 0 of the block object's `+0x20` (1: on) and sends a value
  to the block's slot in the framework (`0x28df35e8` with the node's `+0x30`/`+0x4c`), which mixes the block out and leaves
  the engine running. The slot composite (`0x600004`, one per block slot, 16 in the root graph) holds 1-pole smoothers (`0x80`)
  and mixers (`0x2391`), but no member a Poly instance could find from its own record.

**Poly Idle (`HX_POLY_IDLE`, experimental).** The user wants, as an option (default off), the engine idled while its
block is bypassed, with a short warm-up on enable accepted. Since only the M4 knows the bypass, the M4 sends a flag (an Output
Mixer level code on USB Input Trim, `patch_usbmon.poly_code`, crosspoint 40) when every Poly-engine block in the preset is
bypassed, and `io_mix.asm`'s `ENTRY_9C4E`, on `0x9c4e`'s registry entry, then sets the countdown to 1 before each call: the
engine still runs on its input (its buffers stay current, so enabling it needs no warm-up beyond the next frame), but it never
posts. **First unit run (`HXtra_polyidle_2`, md5 `b95eca8c…`): the unit stopped answering USB about 200 ms after the bypass**,
when the M4 sent the flag from the LED task's tick. Not yet known whether the send from that task or the DSP side hung it; two
bisection images wait for the next power-cycle (`HXtra_polybis_a`: the DSP side alone, the flag set from boot, no M4 sends;
`HXtra_polybis_b`: the M4 sends, the engine not wrapped).
The M4 side has since moved out of the LED task: `src/m4/poly_idle.s` now looks after each call of `0x28dfc0b4` (the M4's
bypass setter, which sends the bypass to the DSP itself), so the flag goes from the same task and under the same locks as a
stock send, with no delay (`HXtra_polyidle_3`).

**Bisection and the fix, on the unit (2026-11-30):**
- `HXtra_polybis_a` (md5 `781b1560…`, the DSP side alone, the flag set from boot, no M4 sends): no hang. With Poly Wham loaded,
  idle 72..73% against 46%, on or bypassed, and bypass toggles work.
- `HXtra_polybis_b` (md5 `0edb6c7e…`, the M4 sending from the LED task, the engine not wrapped): **hung** about 3 s after the
  bypass, as before. So `PARAM_SEND` from the LED task's tick hangs the M4 by itself, whatever the DSP does with the value.
- `HXtra_polyidle_3` (md5 `ac127513…`, the send after `0x28dfc0b4`; test images idle without reading the setting): Poly Wham
  on, flag 0, idle 46%; bypassed, flag 1 within 3 s, idle 72.8..73.3%; on again, flag 0 at once, idle 45%, the countdown
  running. Tone into USB 5 (-20 dBFS, 220 Hz): Poly Wham's octave (-26.6 dB at the 2nd harmonic, peak -26.64, RMS -29.66) is
  the same before the bypass, right after the enable and 5 s later; bypassed, the dry tone. A preset loaded with its Poly block
  bypassed sets the flag (idle 73.5%), and loading thru or a preset with Poly on clears it. USB answered throughout.

## Candidates, by words freed for the cost

1. **NAM's cold code to DDR2** [hypothesis: not built; its loops are small, so they run from the cache]: 309 instructions (about 464 words) at the top of Block 3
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
5. **Stock primitives with short inner loops to DDR2** [hypothesis]: from the loop result above, a primitive whose per-sample
   work is one loop of up to 32 instructions costs only its code's one fetch a call more from DDR2. Find them by reading the
   process code of the primitives the common models use, estimate each one's factor (straight instructions x 3.5 + loop bodies x
   3.5 once + passes x 1, against all at 1), move the cheapest-to-move ones that take the most internal words, and raise their
   models' Table 1 costs by that factor. This is where the big room is (stock code fills Blocks 0 and 1), at a known, small DSP cost.
6. **Cold compiled C to DDR2** [hypothesis: the largest gain]: of the 32,600 words of internal VISA code, the functions reached
   only from boot, the preset load (building the graph, allocating heaps) and the control path can run from DDR2 at a load-time
   cost only. The method: from `visa_dis.py`'s sweep (every call site and branch target is known, `tests/test_visa_dis.py`), build
   the call graph; mark hot everything reachable from the block-processing entry (the graph executor that calls each primitive's
   process code, and the interrupt handlers); the rest is cold. Moving a cold function needs its absolute call sites rewritten
   (CJUMP targets) and its own absolute references fixed; PC-relative branches inside it move with it. If half is cold, that is
   about 16,000 words, several times Block 3's free room.
7. **Per-preset overlays** (copy only the primitives a preset uses into internal RAM at its load) [hypothesis]: the largest gain in
   principle, since stock code fills Blocks 0 and 1 for every model while a preset uses a handful. But stock code calls absolute
   addresses, so each primitive would need relocating, and the load path is not mapped. Not recommended now.

## Next

- Poly Idle (round 7): verified on the unit; use it for a while before a web-page switch. Gains a lot for presets with a
  bypassed Poly block (about 27 points of idle).
- `HX_COLD_MOVE` (round 6) for wider use: more runs of the same kind (48-bit ISA, all references re-aimable), found with
  `patch_coldmove.sites` over round 4's never-called entries, each cut from its stock block so the move stays nearly free in
  Entry 2.
- Build candidate 1 behind its own flag, check a model load's worst block with the DSP meter, and listen for a glitch at load.
- Candidate 2 when the GR meter is next touched.
- Candidate 6: hit counters on the rest of the safe-cold set (6,651 words), then move one confirmed-cold run as a trial.
- Candidate 5's survey: the process code of the primitives the most-used models call, their sizes and loop shapes, ranked by
  internal words freed for DSP cost added.
- If a stock model's code is ever moved, raise its Table 1 cost by its factor (1.2 for a short loop's code, up to 3.5..5.5 for
  straight code).
