# Open items: closed and finished (moved from open-items.md on 2026-12-01)

Kept for the record; current work is in [open-items.md](open-items.md).


## I/O mixer: decisions answered

1. The MIDI CC window. **Answered (2026-11-30): no fixed window.** Leave the levels unmapped and let the user map CCs
   themselves with a "MIDI Learn" style function, saved with the device; use the firmware's own MIDI mapping if it can carry
   the mixer's levels. To research: how stock MIDI/controller assignments are stored and whether a virtual ID can be a target.
   The user's details (2026-11-30): assignments are **global**; Learn starts by **holding the level's knob press and sending
   a CC**. **Built (2026-12-01)** for the Mixer page's levels, kept in HXtra's store; ACTION held and a knob press forgets
   ([features/mixer-screen.md](features/mixer-screen.md), "MIDI Learn"); verified on the unit. Then for every HXtra setting in
   Global Settings (7e48932, 9aa2188): verified on the unit with Path A Out. Forget All (a Mixer section entry and the stock
   confirmation dialog): verified on the unit.
2. Input Mixer levels are stored in bits 24..30 of containers 114, 115, 116, 132, 63, 74, 78, 101. **Answered (2026-11-30):
   not accepted; find another place** for them. It must be safe if the unit goes back to stock firmware and survive a
   power-cycle; per-preset storage (e.g. on the Input block) is acceptable; a file of the fork's own on the unit only once its
   safety is explained to the user. **Done (2026-12-01):** the levels are bytes of HXtra's store (Globals file 7, `HX_STORE`,
   built in with `HX_IO_MIX`); the old bits are read until the first change copies them over (`setting_ids.MOVED`).
3. ~~Remove the phones-mode option (mode 1)?~~ **Yes, remove it** (the user, 2026-11-30). **Done** (io_mix.asm: X_PHM gone, crosspoint 24 ignored; offline tests only, nothing on the M4 ever sent it).
6. EXP 1/2 driving mixer levels: **built (2026-12-01)** as MIDI Learn sources: hold a level's knob and move the pedal; the
   preset's own EXP assignments keep working ([features/mixer-screen.md](features/mixer-screen.md), "MIDI Learn"). Verified on
   the unit with injected pedal moves; a real pedal is still to try.

## DDR2: finished rounds

1. Done (round 4): of 5,072 words counted, 856 never ran, 2,439 ran only at boot or a preset load, and 1,777 run all
   the time. The tuner, snapshots and the looper woke nothing new. Still untested: knob turns on a block.
2. Trial-move confirmed-cold words (about 2,260 never run after boot; ddr2-speed.md round 4). Round 5 built and checked offline:
   run 0x8c462..0x8c5b1 (504 words) moved to DDR2, all 245 call sites re-aimed, old run trapped (`HXtra_move_1`, NAM off).
   Verified on the unit: no stray entry in boot, 9 test presets, the 72 presets, tuner/snapshots/looper; the moved code ran
   only for the Grammatico GSG (loads, knob turns), whose output matched a reference image to 0.1 dB.
   Done (round 6): `HX_COLD_MOVE=1` makes the move in a build, cut from its stock block (36 bytes of Entry 2); `block3.py` puts
   the GR meter's code in the freed words, so GR fits beside 3 NAM slots. Same audio and GR meter as without it on the unit
   (`HXtra_cold_move_1` vs `HXtra_cold_ref_1`), 14 test presets and 72 user presets load. Next: more runs like it; the VISA
   cold code needs re-encoding or VISA DDR2; a web-page switch later.
3. Done (2026-11-30): they are not non-Poly. All eight heavy presets hold a Poly model (Downtune 574 in five, Wham 575 in
   three), none of the 65 light ones does, and on the unit any Poly block, **bypassed or not**, adds about 27 points of
   background (Wham, Pitch 34%, Downtune 31%, empty preset 7%; ddr2-speed.md round 7). Wanted by the user as an
   option (default off): idle a bypassed Poly block's engine. Built as `HX_POLY_IDLE` (Global Settings > Poly Idle), the
   engine kept running but its analysis frames held. **Verified on the unit** (`HXtra_polyidle_3`): bypassed, idle 46% ->
   73%; enabled again, the same sound at once. The first version hung the unit because it sent from the LED task's tick
   (bisected: that send alone hangs the M4); it now sends after the stock bypass setter. Next: a web-page switch after use.

## Issue #2: findings (2026-11-30 .. 12-01)


The user's scope (2026-11-30): MIDI for the fork's features (mixer levels, Metronome, FX Loop gate, GR meter, USB routing), and
MIDI mapped to the unit's **physical controls**: knob turns and presses, switches ("left knob turn", "left knob press"), so a
MIDI controller can work the panel.

**Findings so far (offline, 2026-11-30):**
- **EXP 1 and EXP 2** reach the same controller dispatcher as MIDI CCs: `0x28de0f24` reads a pedal (`0x28db9270(index,
  &value)`) and calls `CONTROLLERS_CC` (`0x28dde408`) with controller 1 (EXP 1, call at `0x28de12ba`) or 2 (EXP 2, `0x28de1282`).
  The Output Mixer already owns the MIDI CC call (`0x28d9b91a`, `um_midi`), so the pedals can be taken the same way: own those
  two calls, move the levels assigned to the pedal, then call the stock dispatcher so block assignments still work.
- **MIDI Learn** (the user's design: hold a level's knob press and send a CC; global) generalises to the pedals: while a level's
  knob is held, the next CC **or pedal movement** binds to it.
- **The user accepted the Globals file 7 plan and its implications (2026-11-30)**, below; before building on it: the static check
  of the stock opens, then a RAM-run unit test (write, power-cycle, read, stock boot, read), which writes the unit's flash and so
  needs the user's yes first.
- **Phones:** with the mixer Off the phones are stock; only with it On do they take their own (Headphones) level (the user, 2026-11-30;
  `io_mix.asm` skips every row while `X_ON` is 0).
- **Where assignments can live** (also the Input Mixer's levels, which must not stay in bits 24..30). The user's rules: safe if
  the unit goes back to stock, survives a power-cycle; a file of the fork's own is acceptable only if safe and explained first.
  - The Globals store (eMMC sector `0x1ee13`) has **8 files of 20 sectors** (10 KiB; two ping-pong copies of about 5 KiB each,
    with a length, sequence number and CRC: the fixed-slot store of [m4/presets.md](m4/presets.md)). The stock save worker
    (`0x28e1ee68` -> `0x28de9748(file)`) writes **files 0, 1, 2, 4 and 5 only**, and the boot reads back 2, 0 and 1
    [verified offline]. **File 3 is the "SetlistDirectory"** (another writer, `0x28deeef0`: read at boot by `0x28df1d04`,
    rewritten on a setlist rename `0x28df11c4` or a bad read, deleted by the "Resetting Presets and IRs" boot reset
    `0x28df1018`): not ours. **Files 6 and 7 are never opened for writing or deleted by any stock path**, and nothing wipes
    the whole Globals store (no format or CRC/version wipe in `fs_init`; the delete-all `0x28daa558` and the factory restore
    `0x28d9cb10` are used on other stores only; "Resetting Globals" rewrites files 0, 1, 2, 4, 5 and erases nothing).
    The one stock reader of 6 and 7 is HX Edit's whole-store dump (`0x28e19f94` -> `0x28e15f70`, every file 0..7, read
    only); no stock path writes a store from HX Edit by that registry. [verified offline, 2026-11-30: every caller of the
    four open wrappers and of the delete functions; the Globals fs objects are `0x2821e0fc` (settings) and `0x2822a240`
    (the name registry's "Globals")]
  - **Proposal: an HXtra file, Globals file 7.** The M4 would write it with the stock store calls (open `0x28daaad8`, write
    `0x28daa368`, commit `0x28daa1e4`), which keep two copies and a CRC, so a power cut during a write leaves the last good copy.
    Stock firmware never reads it, so going back to stock just leaves it unused, and coming back to HXtra finds it again.
    It would hold the MIDI Learn and pedal assignments and the Input Mixer's levels (room for far more).
  - **Verified on the unit (2026-12-01):** a record written to file 7 from the settings save job survives reboots, a stock
    boot and a real power-cycle with the installed stock firmware running ([m4/settings.md](m4/settings.md)). From the boot
    task the same calls hung the unit: the store module must read and write from the save job's task. RAM runs keep writes in
    SDRAM unless run with `--writes 1ee9f-1eeb3` (file 7's sectors only; the user allows file 7 writes from test images).
  - **Still open:** what HX Edit does with a non-empty file 7 in its dump (the user will take an HX Edit backup now that file
    7 holds a test record); whether the Line 6 Updater's flash erases the Globals sectors.

