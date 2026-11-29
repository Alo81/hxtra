# SHARC tools, the primitive registry and control functions

The SHARC toolchain, the primitive registry, wrapping a primitive with a kernel of our own, and how control functions are called. Status tags as in [conventions.md](../conventions.md).

## Tools and kernels

- `tools/sharc/sasm.py`: assembler. `tools/sharc/ssim.py`: simulator (the `MANT` ALU op `0xAD` is not modelled). `tools/sharc/visa_dis.py`: disassembler for Entry 2's ISA and VISA code ([visa.md](visa.md)). Labels are case-insensitive (`fp_cur` clashes with `FP_CUR`). `IF EQ DM(I5,1) = I4` is illegal: copy to a data register first.
- `tools/sharc/nam_multi.py` generates the NAM A2 Lite kernel (checked in the simulator against `src/sharc/nam_a2.asm`).
- **Primitive registry**: in Entry 2's data at DM `0x200000`, 2256 words, 8-word entries `[id, init_fn, 0, 0, ctrl_fn, process_addr, dm_words, pm_words]`. A primitive's process code address is word 5.
- **Registry-wrap technique [verified on unit for the transport]**: `tools/patch_amp.py patch --wrap-prim ID:ADDR` repoints a registry entry's process address at a custom kernel, which `CALL`s the stock address first (`ORIG`) and then does its own work. The patch asserts that the stock address equals `ADDR`, and adds a new tag-4 LDR block. No graph surgery is needed.
- Custom kernels: save and restore what they use (MODE1, R0..R7, I4..I6, L4..L6); clear `PEYEN|BDCST9` while running.
- A kernel is installed as the entry of an otherwise unused primitive; `patch_amp.py patch --asm file.asm` places code at the addresses the `.section` lines give.

## Where the primitives' code is, and which models use them [verified offline, 2026-11-28]

Read from the stock registry (Entry 2's tag-4 block at `0x200000`, 8-word rows: id, ..., +4 the control function, +5 the process code) and every model blob's node tree in Entry 4, each composite expanded to its leaf primitives with `entry4_blob.parse_composite` (every member kind), mono and stereo blobs of a model counted as one model by display name.

- **282 primitives.** By process code:
  - 190 in 48-bit ISA in internal PM (`0x8cdbb..`);
  - 4 in VISA in internal memory (`0x13ac4a..0x183138`, [visa.md](visa.md)), among them the Looper's `0x271e` at `0x182d07`;
  - 88 in VISA in DDR2 (`0x6xxxxx`). These are ids `0x1`..`0x67`, the parameter-map ops (`0x2a`, `0x2b`, `0x43`, `0x54`, `0x58`, ...): no model's node tree has one. **No audio-rate code of stock runs from DDR2.** Control functions (+4) are DDR2 VISA throughout, as `0x60c964` is the Looper's.
- **Shared code**: the three Invective amps (blobs 800/814, 801/815, 816/828) use 19 primitives and every one is shared with another model, so removing them frees no DSP code. Only 25 models have a primitive no other model uses; the largest, as the distance from its process entry to the next primitive's or its LDR block's end (an upper bound: a helper between them may be shared):

| model | its own primitives | internal code, at most |
|---|---|---|
| Looper Mono, Looper Stereo, Shuffling Looper (`0x271e`, `0x9c53`, `0x9c54`) | 3 | `0x271e`: ~801 VISA parcels (16 bits each, ~400 words); the other two ~6 instructions each |
| Industrial Fuzz | 1 | ~182 |
| HX Room | 2 | ~179 |
| Hot Springs | 1 | ~107 |
| Grammatico GSG | 1 | ~96 |
| Dynamix Flanger | 2 | ~89 |
| the other 19 | 1..3 each | 3..66 each |

- All 25 together: ~1,040 ISA instructions and the Looper's ~801 VISA parcels. Primitives with internal code that no model and no parameter map uses: 20 (~519 instructions by the same measure; `UNUSED_SHARC_PRIMS` lists 24, by Blob 0's members).
- Factory presets that use these models have not been counted.
- **48-bit ISA code runs from DDR2** [verified on unit, 2026-11-28; layout from the ADSP-214xx Hardware Reference rev 1.1, pages 4-44..4-48 and 4-91]: the sequencer fetches ISA from bank 0's normal-word addresses `0x200000..0x5fffff` and VISA from `0x600000..` (stock's). On the x16 DDR2 the instruction at L is the three 16-bit units from 3L, least significant first, and data word D the two from 2D, low half first, so an ISA function at L is loaded as the 32-bit words `pack_init_l48` packs, written as data (tag 4) from 3L / 2; L even keeps that whole. The manual says to keep code out of `0x5ffffd..0x5fffff` and `0x600000..0x600008`. Only ISA addresses up to `0x5fffff` (data words up to ~`0x8fffff`) can hold code.
  - The test: USB & Send Routing's control function `CTRL_80` (27 instructions, absolute jumps only, so its encoding is the same at any address) at ISA `0x21a000`, data words `0x327000..0x327029` (above NAM's DDR2 tables, which end at `0x324ce6`, and below Heap 4 at `0x328000`; no other block of the build writes there), with the Level gain `0x80`'s registry row (`0x200298`) pointing its control function there. On a RAM run of the full selection (2 NAM slots, file MD5 `8caf9f2f6b9976d99205da8d09395668`), the Volume knob, Path A Out changes (the mode `CTRL_80` decodes), Level changes and preset loads all worked as with it internal. Its cycles were not measured; external code goes through the 32-entry instruction cache, so it is for control-rate code.

## Control functions [verified offline]

- **[verified on unit]** A primitive's control function is called as (pid R4, pointer to the value R8, the core's state R12). R8 is one slot shared by all pids, followed by the writers {pid, 1, core}; R12's first words are the core's DM block (start, end, start), then its PM block. The value is not on the stack (`DM(1, I6)`) or in the core's state.
- A registry entry's `init_fn`/`ctrl_fn` addresses such as `0x6100bd` are VISA (16/32/48-bit) code in DDR2: short-word address `0x600000 + 2 * (word - 0x300000)`, from Entry 2's tag-10 boot blocks at `0x300000`. In each 32-bit word the low half is the first parcel: in that order, the 48-bit `MODIFY(I7,-2)` (`1607fffffffe`) occurs 229 times. `ssim.py` does not run VISA; [visa.md](visa.md) has its encodings.
- The generic store `0x611ddd` and `0x6100bd` copy R8 and R12 into I4 and I5 (in `0x611ddd`, `I5 = R8` = 32-bit `70be 0abf` and `I4 = R12` = `70fe 0a3f`; first read as `R0 = R8` / `R0 = R12` from their first parcels) and compare the pid in R4 with `COMPU(R4, ...)`: the C calling convention, arguments in R4, R8, R12 (decoded with `visa_dis.py`).
- In the Deluxe Comp, no member primitive uses the generic store: `0x239d` has none, and `0x102`, `0x271a`, `0x89`, `0x80` each have their own.

How the ABI was found, image by image: [features/gr-meter-log.md](../features/gr-meter-log.md) (Knobs-to-meter to Value-at-R8).
