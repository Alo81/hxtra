# Open items: the fork's work in progress (as of 2026-12-01)

## Now (keep this block current and the file under ~150 lines: the flow hook shows the first 150)

**Current state**
- Branch `ddr2-bench` in `F:/repos/hxtra-work/pagewt`: Panel MIDI pushed (2498f42); the Save guards are next.
- Worktrees: `pagewt` (work), `pagebuild` (detached, image builds), `spikewt`/`spikebuild` (mem-read spike, merged; can go).
- No agents or background jobs running. The unit runs the RAM test image `HXtra_panel_midi_3.hxf` (md5 c9388375..., e0496bf), Panel MIDI Off, preset 27A loaded, on Global Settings Mixer, Main L.
- Mixer-page deadlock (Main L -> page 2 froze the unit until the watchdog): fixed in 0eef699 and 4a12e3b on `ddr2-bench` only; the pushed `io-mixer-page` branch still has it.

**Work order**
1. Panel MIDI: built, final review done and its fixes made (CC 9 = 3 refused on the Save screen, where stock would quick-save; the Mixer
   lock fix rechecked on `HXtra_panel_midi_3`, run `panel_midi_3`; [features/panel-midi.md](features/panel-midi.md)). Not checked on the unit:
   CC 9 = 42-51, 12/13, 34, 36, knob presses. Next: the user's review, then push.
2. Stereo mode for both mixers with the Stadium-style mixer map
   ([../superpowers/specs/2026-12-01-stereo-mixer-design.md](../superpowers/specs/2026-12-01-stereo-mixer-design.md), approved):
   its plan (superpowers:writing-plans) next.
3. The on-screen message when MIDI Learn learns or forgets.

**Waiting on the user**
1. (Decided 2026-12-02, not built yet: next step.) Panel MIDI Save guards: ignore a repeated CC 9 = 3 for ~1 s (stock tick),
   and CC 9 = 39 does nothing on the Save screen. Brief: the "Save guards" follow-up in the SDD ledger (`.superpowers/sdd/`).
2. An HX Edit backup with a non-empty file 7 (Issue #2 below).
3. Open: on the Mixer page the first Upper Knob -1 after a +1 was lost once (run `panel_midi_3`; `mp_turn`/`mp_step`?).

**Recent decisions (2026-12-01)**
- Mixers: Off / Mono / Stereo switches, separate for Output and Input; each mode keeps its own settings; per-source balance (no
  output balance); one MIDI map for both modes; balances have no mono partner in Learn. Design approved: balance in 1 dB cut
  steps; a CC while a mixer is Off sets its last mode silently; the mixer map stays on under Omni; an Input mode-switch click
  is acceptable.
- Snapshots stay local, never committed; the snapshot fixture comes before Panel MIDI.
- Dev images pack at zlib level 0; `-n auto` sizes test workers to the idle CPUs and free memory.
- The flow status hook points here from `F:/repos/hxtra/.claude/status-path` (not from the pagewt worktree: the user's choice).

**Gotchas**
- One full test suite at a time across sessions: two overlapping heavy runs froze the PC (2026-12-01).
- The web page's BUILT_MD5 is the whole-file MD5 at zlib level 9; other build pins use the payload MD5.
- Sending every level code from MIDI receive's task hangs the unit; send only the changed codes there.
- Closed items and finished rounds: [open-items-history.md](open-items-history.md).

The decisions, unit checks and follow-ups still open on Alo81/hxtra's work, kept here so work can continue on any machine.
Findings themselves belong in their research notes (linked). Update this note when an item opens or closes. Status tags as in
[conventions.md](conventions.md).

## Branches (Alo81/hxtra)

| Branch | Holds | State |
| --- | --- | --- |
| `io-mixer-page` | the I/O mixer: Output and Input Mixers, the Mixer page, MIDI CCs, live meters; includes `io-mixer` and `io-mixer-ids` | pushed, no PR |
| `ddr2-bench` | fork #6 research ([sharc/ddr2-speed.md](sharc/ddr2-speed.md)), its test benches, `tools/unit/`; includes `io-mixer-page` and `dev-tooling` | pushed, no PR |
| `dev-tooling` | Ghidra projects, parallel tests, tests clean on Windows ([../tooling.md](../tooling.md)) | pushed, no PR |
| `usb-monitor-send-volume` | upstream PR #228: the Volume knob on the Send jacks (fixes #226; also fixes #227) | pushed |
| `research-dsp-room`, `tests-on-windows` | earlier research (48-bit ISA runs from DDR2) and test fixes | pushed |

The fork's own issues: #1 universal mixer (the I/O mixer), #2 every control MIDI-mappable (panel controls: a proposal after the Helix Stadium's map, [features/panel-midi.md](features/panel-midi.md)), #3 tempo-synced tremolo pan, #4
pitch-shifted multi-tap sequencer delay, #5 USB host-brain expansion, #6 time-insensitive DSP code in DDR2.

## I/O mixer (fork #1, `io-mixer-page`)

Design and findings: [features/io-mixer.md](features/io-mixer.md), [features/mixer-screen.md](features/mixer-screen.md).

**What is built and checked on the unit** (image `HXtra_meters_7` and earlier):
- **The Mixer page.** It takes over the whole screen, hosted in the Global Settings view, opened by a long-press "Mixer"
  footswitch function (FS6..FS10) or the Global Settings entry, and left with VIEW.
  - **Controls:** knobs 1..3 and the Lower Knob set A L, A R, B L, B R of the current output; the Upper Knob sets that
    output's overall level (-60..+12 dB); PAGE steps through the outputs and wraps.
  - **Knob press** toggles a level between its default and the other end (0 dB / Off).
- **MIDI CCs** (window 82-119 or 90-127, 38 CCs): sweeps to about 550 CCs a second pass.
- **L/R mapping:** Main ch 0 = L, phones ch 0 = L.
- **Live meters:** peaks and clip for six outputs and four inputs, read after the faders, shown at the bottom of the Mixer
  pages and as a top strip (footswitch function "Meters"). The panel flicker is fixed (`scan_wait`).

**The user's design answers** (2026-11-29), to follow when continuing:
- Levels are set on the unit, never fixed at build time. The Volume knob affects every output.
- Paths A+B merged must still reach Main, Send and phones at once, fully configurable.
- Every level is MIDI-adjustable. Levels are -inf and -60..+12 dB in 1 dB steps.
- Knob vs phones: a choice inside the stock Volume Knob Controls setting if possible.
- Order: the mixer page, then the Input Mixer, then the Split Mixer. Per-preset storage, or mixer options on the presets'
  Input/Output blocks, comes after the global page.
- A web-page option only once the feature is complete.
- Send follows the Volume knob when Volume Knob Controls includes it (agreed). A later option could let Send ignore the knob.

**Decisions still open**
Answered and built (MIDI Learn, Input Mixer storage, phones mode removed, EXP as Learn sources): see the history.
4. Coordinate with upstream's Phones block PR #224.
5. Merge plan: what goes upstream from `io-mixer-page`, and in what pieces. The widened virtual IDs (`io-mixer-ids`, 0xcc..0x17d)
   need review first; everything builds on them.
**Unit checks still to do**
- **A stuck-levels state.** Seen once: every level change was ignored by the DSP until a reboot. Not reproduced. Next time,
  read `um_level_now`'s handle.
- **Persistence.** Mixer levels survive a power-cycle and a stock boot; the guards read old values as unset.
- **Input Mixer.**
  - Every Input select with Off is stock; On routes Return to path A.
  - Input Sidechain still keys; bits 24..30 persist; DSP % unchanged.
  - The user wants mono/stereo-preset and one-/two-input cases added to the tests.
- **Main+Snd.** Path A Out Main+Snd (`main_send.asm` `MAIN_FLIP`) may send L/R swapped to Send, since it relied on the old
  "Main ch 1 = L" reading. Also confirm Send ch 0 = L.
- **SEND meter.** It shows only onsets in the user's "Mix" preset (path B's gate?).
- **Input meters.** Checked with a synth on Input; recheck after any meter change.
- **Feel.**
  - Enum settings on the page need about 4 clicks in one burst.
  - A turn right after a page change was dropped once.
  - Physical knob feel.
- **Split Mixer probe** (not built): is Input B a second `0x600000` composite, and which input runs first in a block?
- **Test steps for the user.** Input Sidechain and USB monitoring had none; write them.

**Research leads** (features/io-mixer.md):
- New mixer sources for issues #190, #207, #148, #192: Aux In -> Main is root m24 -> m25 `0x25e8`, Main's stereo bus 2,
  before the Global EQ. #207 means redirecting m25's call to bus 1 (phones).
- A FOH Send for #133: add `main_send`'s `S_USB12` (Main before the EQ and the knob) into Send instead of `S_MAIN`.
- Next offline: the dry Main inputs (USB 5/6) inside `0x600000`, for #190 and #148.

## DDR2 and DSP headroom (fork #6, `ddr2-bench`)

Everything measured so far is in [sharc/ddr2-speed.md](sharc/ddr2-speed.md). Round 3 (2026-11-30) found that the background
is a steady ~7.7% of a block in most presets, and idle is under 10% in 12 of the user's 73. So only rarely-run code can move
to DDR2 for free; busy background code can't. Next:
Done: rounds 4-7 (the cold-code move `HX_COLD_MOVE`, Poly Idle `HX_POLY_IDLE`): see the history. Next:
4. Deway's USB timeouts with 21% idle left: the scheduler's task priorities.
5. Candidates in the note's list (NAM's cold code, our own once-a-block code, stock primitives with short loops).

## Issue #2 (Panel MIDI and the fork's features)

The user's scope (2026-11-30): MIDI for the fork's features and for the unit's **physical controls**. Design:
[features/panel-midi.md](features/panel-midi.md). Built so far: MIDI Learn with CCs and EXP 1/2, kept in HXtra's store (Globals
file 7, verified across reboots, a stock boot and a power-cycle; findings in [open-items-history.md](open-items-history.md)).
**Still open:** what HX Edit does with a non-empty file 7 in its dump (the user takes a backup); whether the Line 6 Updater's
flash erases the Globals sectors.

## Test presets

A standard set for benches and QA, loaded into the edit buffer from files; any that must live on the unit go from the last bank
backwards (42C, 42B, ...), which the user allows without asking (2026-11-30). Blocks from `tools/unit/models.py` (the firmware's own model table and parameter records; 131 of the
142 models in the user's presets come out exactly as stored, the rest are listed there). Built by `tools/unit/testpresets.py`;
nine load and read back exactly (2026-11-30): thru, both Poly engines, both loopers, long delays and reverb, NAM x2 and the
Metronome, FX Loop + Noise Gate + compressor, and an A/B split. Still to add: the heaviest-DSP preset, routing beyond A/B
(mono/stereo, one or two inputs, Send/Return), snapshots with differing values, and controllers.

## Upstream

- #227: reproduced and fixed by PR #228 ([sharc/usb-routing.md](sharc/usb-routing.md)); no information needed from the
  reporter.
- Planning other open upstream issues is out of scope for now (the user, 2026-11-29); existing plans are in
  [issue-plans.md](issue-plans.md).

## Ideas to look at later

- Mixer level labels that read source to destination ("A Left > Main L").
- A test preset for routing order: 2 Stereo Dual Delays, one per path (A: L 0 ms, R 250 ms; B: L 500 ms, R 750 ms). Listen
  to the order of the repeats.
