# Stereo mode for the Output and Input Mixers: design

Status: designed with the user and approved on 2026-12-01; nothing built. Written for a builder who knows the HXtra tree; the mixer as it is today is in
[io-mixer.md](../../research/features/io-mixer.md) and [mixer-screen.md](../../research/features/mixer-screen.md), the planned MIDI
work in [panel-midi.md](../../research/features/panel-midi.md).

## Intent

The Output Mixer is built as six mono outputs (Main L/R, Send L/R, Phones L/R, each its own mix of four mono sources A L, A R, B L,
B R) and the Input Mixer as two mono rows (Input L/R, each a mix of Main L/R and Return L/R). That suits a player who wants full
control of every jack. A player with a stereo rig thinks in three stereo outputs fed by two stereo sources, and eight pages of four
mono crosspoints is the wrong tool for them. The user (2026-12-01): "6 mono vs 3 stereo just match different use cases, and someone
might reasonably want/expect either." So both are first-class modes, chosen per mixer, and the MIDI mapping works in both, each CC
driving the logically matching control of the mode in use.

## Terms

- **Sources** (what is mixed): **A** = path A's output (bus A: path A's Output block on Main, USB 1/2 playback in it); **B** = path B's
  output (bus B: path B's Output on Send, plus Send/FX Loop blocks' sends and USB 3/4 playback). For the Input Mixer: the **Main** and
  **Return** input jacks, each a stereo pair.
- **Outputs** (where it goes): the three stereo jack pairs **Main**, **Send**, **Phones**; for the Input Mixer, the **In Block**
  (the Input block's L/R). Stock wiring is A → Main and Phones, B → Send; the mixer exists to break that wiring.

## Goals

1. Each of the two mixer switches becomes **Off / Mono / Stereo** (the user: separate switches for Output and Input).
2. In Stereo, each output has five controls: **A Level, A Bal, B Level, B Bal** and the **output's own level**. The In Block has
   four: **Main Level, Main Bal, Return Level, Return Bal** (no own level, as today).
3. **Each mode keeps its own settings** (the user): switching modes never changes the other mode's values; switching back restores
   the mono setup, cross-feeds included.
4. **One MIDI map for both modes** (the fixed Stadium-style mixer map), each CC driving the matching control of the mode in use.
5. **MIDI Learn follows the mode:** a CC learned on a control drives its partner in the other mode.

## Non-goals

- No change to the DSP (`src/sharc/io_mix.asm`) or its level codes.
- No output-wide balance (the user chose per-source balance: tilting a whole output is A Bal and B Bal turned together).
- No stereo form of USB to the computer; USB stays stock as today.
- No per-preset mixer; it stays global.

## Anti-goals (a failure even if it works)

- A mode switch that silently changes or loses the other mode's settings.
- A MIDI CC sweep that hangs the unit (as `HXtra_mixer_page_4` did when one CC sent every code from MIDI receive's task).
- A unit that has the mixer On today coming up different after the update.

## Approaches

1. **The M4 translates stereo controls into the existing mono levels (chosen).** The DSP already mixes any source into any jack at
   any level. In Stereo the M4 computes the 24 crosspoint levels, the six outputs' own levels and the eight Input Mixer levels from
   the stereo settings and sends those codes in place of the mono settings' codes. DSP unchanged, no Block 3 cost.
2. **Stereo controls on the DSP** (new codes, the mixer code doing the maths): rejected. Block 3 has ~440 words left beside 2 NAM
   slots, and it buys nothing over sending codes the M4 already sends.
3. **Stereo as a view written into the mono settings** (no new storage): rejected by the user, because a mode switch would overwrite
   the mono setup (Goal 3).

## Settings and storage

- **Mode switches:** `io_mixer.on` (0xe6, container 114 bits 0..1) and `input_mixer.on` (0x100, container 132 bits 2..3) already
  have 2 bits. Values become 0 Off, 1 Mono, 2 Stereo; labels "Off", "Mono", "Stereo". Today's On (1) reads as Mono, so an
  existing unit is unchanged (anti-goal 3). Both stay on the Mixer section's first page.
  The DSP side needs nothing for value 2: `um_code` tests the Output mode for nonzero (`usb_monitor.s` ~247) and `X_INON` is a zero
  test (`io_mix.asm` ~437), so Stereo reaches the DSP as On [verified offline: read by the review, 2026-12-01].
- **New stereo settings, 18,** in HXtra's store (`setting_ids.STORE`, Globals file 7, one byte each). The record has 32 bytes
  (`STORE_BYTES`), bytes 0..8 used, so these take 9..26 and leave 5. If later features need more, the builder grows the record
  (tag 1's length; the store holds 512 bytes of records) [hypothesis: not checked that nothing assumes 32]. Virtual IDs from 0x111
  (proposed; the builder takes the next free ones):

  | Output | Settings | Defaults (= stock wiring) |
  | --- | --- | --- |
  | Main | `output_mixer.st_main_a`, `_a_bal`, `_b`, `_b_bal`, `_level` | A 0 dB, B Off, balances C, level 0 dB |
  | Send | `output_mixer.st_send_…` (same five) | A Off, B 0 dB, balances C, level 0 dB |
  | Phones | `output_mixer.st_phones_…` (same five) | A 0 dB, B Off, balances C, level 0 dB |
  | In Block | `input_mixer.st_main`, `_main_bal`, `_return`, `_return_bal` | Main 0 dB, Return Off, balances C |

- **Level values** as the mono levels: Off, −60..+12 dB in 1 dB steps (the existing 74-value table); a press resets to the
  default, and at the default toggles 0 dB ↔ Off, as today.
- **Balance values** (proposed, chosen by the user 2026-12-01): 0..122, 61 = **C**. Below 61, "L n" with n = 61 − value: the right side is n dB
  down. A side whose level minus its cut falls below −60 dB is Off, so value 0 (n = 61) is always "L Off", whatever the level. Above
  61, "R n" likewise (122 = "R Off"). A press resets to C.

## Translation (M4, what gets sent)

For a stereo output O with source S at level `lvl` (dB or Off) and balance cut `n` on one side:

- O L ← S L at `lvl − (n if the cut is on L)`, O R ← S R at `lvl − (n if on R)`; below −60 dB or Off → Off.
- The cross-feeds O L ← S R and O R ← S L are Off.
- O L's and O R's own levels = O's own level.
- The In Block the same way, with Main and Return as the sources and Input L/R as the rows.

The send points stay where they are (`src/m4/usb_monitor.s`): `um_levels` (preset load, boot, a mode change) sends the mode code and
every code, now computed from whichever mode each mixer is in. A turn of a stereo control re-sends everything through `um_apply`, as
a mono level's turn does: `um_changed` recognises only the LEVEL/INPUT/OUTL ID ranges today (~164-182), so the 18 new IDs join that
test, or a turn sends nothing. A full re-send from the UI task is fine, as it is for Mono today (only the MIDI task hung). A MIDI CC
sends only the codes that control changes (`um_level_now`'s path): **two codes per stereo CC** (one per side)
instead of one. Keep it at that: never the full set from MIDI receive's task (anti-goal 2). A mode change sends the full set, as
a Mixer On change does today. The Output Mixer ramps each level change; the Input Mixer steps, so an Input mode switch may click
[hypothesis; acceptable for a setting change].

## The Mixer pages

The section keeps its two stock pages (1: Mixer Output, Mixer Input, MIDI CCs; 2: MIDI Learn Forget, Panel MIDI) and then shows the
drawn pages of the modes in use:

| Output | Input | Drawn pages |
| --- | --- | --- |
| Stereo | Stereo | Main, Send, Phones, In Block (4) |
| Stereo | Mono | Main, Send, Phones, In Block L, In Block R (5) |
| Mono | Stereo | Main L … Phones R, In Block (7) |
| Mono or Off | Mono or Off | today's 8 |

A stereo output page (Main shown; Send and Phones are the same with their own title and values):

```
┌──────────────────────────────────────────┐
│ Main                        Level 0 dB    │ ← Upper Knob: Main's own level
│  ┃┃┃  ╎╎╎  ╎╎╎   ╎╎                       │ ← fader strip: every shown page, this one lit
│  Main Send Phones In Blk                  │
├──────────────────────────────────────────┤
│  A Level   A Bal     B Level   B Bal      │
│   0 dB      C         Off       C         │
│  ██████    ──┼──      ─────    ──┼──      │
└──────────────────────────────────────────┘
   Knob 1    Knob 2    Knob 3    Lower Knob
```

The stereo In Block page: Main Lvl, Main Bal, Rtn Lvl, Rtn Bal on Knobs 1..3 and the Lower Knob; no own level (Upper Knob does
nothing), as today.

- A level column draws its bar as today; a balance column a centre tick and a marker at its position.
- The fader strip shows levels only (a stereo output's group: A, B, its own level); balances are on the pages.
- Labels: "Path A"/"Path B" wherever they fit the 80 px column in the page font, else "A Level"/"A Bal" (measure on the unit, as
  "Return L" was); the user asked that the sources not be confused with the Send jack.
- PAGE wraps over the shown pages; a press resets; a held knob arms MIDI Learn; the long-press "Mixer" function opens the first
  shown drawn page; ACTION + knob forgets, all as today.
- **Open (builder research):** the section's page count is fixed at build time today (`mixer_page.PAGES`: 2 stock + 8 drawn). The
  shown set now changes at run time (4..8). Either the stock section's page count can be changed at run time, or the drawn slots stay
  8 and `mp_release`'s PAGE handling skips unused ones (it already owns the wrap). Find which, with the snapshot emulator.

## MIDI: the fixed mixer map in both modes

**Where the channel is (found 2026-12-01, offline).** `um_midi` gets only `(cc, value)`, and only for Base-channel CCs: the two
MIDI receivers (`0x28d9b934`, `0x28d9baf8`) compare the message's channel with the Base Channel (`GET_VALUE(9)` at `0x28d9ba3e`
and `0x28d9bc02`, r4 = the message: `+0xc` channel, `+0xd` CC, `+0xe` value) and drop every other channel before MIDI receive
runs. The mixer map therefore wraps those two `GET_VALUE(9)` calls and handles a CC on channels 3..6 there, before the stock
code drops it (details in panel-midi.md, Firmware findings). Learn stays channel-blind, as today.

**The mode is per mixer:** channels 3..5 follow the Output Mixer's mode, channel 6 the Input Mixer's (with Output Stereo and Input
Mono, CC 13 on channel 3 is Main's A Level and on channel 6 Input L ← Main L).

The Stadium-style map (panel-midi.md, Build plan item 2; replaces today's CC 82-119 / 90-127 windows; Output Mixer > MIDI CCs becomes
Off / Stadium map). Channels 3 Main, 4 Send, 5 Phones, 6 In Block, as agreed; a channel that is also the MIDI Base Channel stays quiet,
except under Omni: with the Base Channel at Omni the mixer map stays on for channels 3..6 (the user, 2026-12-01), since CC 11..20
have no stock use.

| CC | Mono (agreed 2026-12-01) | Stereo |
| --- | --- | --- |
| 11 | output L's own level | the output's own level |
| 12 | output R's own level | nothing |
| 13 | A L into L | A Level |
| 14 | A R into L | A Bal |
| 15 | B L into L | B Level |
| 16 | B R into L | B Bal |
| 17–20 | A L, A R, B L, B R into R | nothing |

In Block (channel 6): A = Main input, B = Return input; CC 11/12 nothing (no own level). A level CC scales 0..127 to the 74 steps
as today (round(v × 73 / 127)); a balance CC to 0..122 (round(v × 122 / 127); 64 → 61 = C). With a mixer Off, its CCs act in the
mode that mixer was last in (the settings change, silently until the mixer is on), as the CC window does today (the user,
2026-12-01). Off is one value of the 2-bit switch, so the builder keeps each mixer's last non-Off mode (a byte of the 5 spare
store bytes, or a spare bit); Mono when it was never set.

## MIDI Learn across modes

Learn binds a CC (or EXP) to a setting ID, as today (store tag 2, a byte per source = ID − 0xcb; IDs to 0x1ca fit). Each stereo
control has a fixed **mono partner**, the control the fixed map puts on the same CC:

| Stereo control | Mono partner |
| --- | --- |
| O's own level | O L's own level |
| A Level / B Level | O L ← A L / O L ← B L |
| A Bal / B Bal | none |
| In Block Main Lvl / Rtn Lvl | Input L ← Main L / Input L ← Return L |
| In Block Main Bal / Rtn Bal | none |

**Balances have no mono partner in Learn** (the user, 2026-12-01): a learned balance CC does nothing while its mixer is in Mono,
so a balance knob can never quietly open a cross-feed (a centred balance would otherwise set it to about −24 dB). The fixed map is
unchanged: CC 14/16 still set A R / B R into L in Mono.

When a learned CC arrives and its setting belongs to the mode not in use, it drives the partner instead, scaled as the partner's
own CC would be (a level 0..73, a balance 0..122) from the CC value, exactly as the fixed map treats that CC number in that mode. A mono setting with no
partner (O R's own level, O L ← A R and ← B R, the four "into R" levels, Input L ← Main R and ← Return R, Input R's four) does
nothing while that mixer is in Stereo. One table in the
firmware; the learn store's format does not change.

Today's Learn apply path (`ml_index`, `um_cc_level`, ~357-395 and ~616-632) assumes the 38 mono levels' index space; any other ID
goes through the generic `VIRT_POS` path (`ml_apply`), which sends no DSP code. So the stereo controls need their own apply and send
path (two codes a CC, as above) beside the partner lookup. (The tag-2 comment in `hxtra_store.py` still says "index + 1"; the code
stores ID − 0xcb: fix the comment in passing.) CC 9, 11–20 and 37–42 stay unlearnable (decided earlier).

## Build order

1. Panel MIDI first, as planned (independent of this).
2. This design together with the Stadium-style mixer map (they share the CC table above).
3. The on-screen learned/forgotten message after.

## Tests

- Offline: the translation (each stereo control → its codes, cuts, Off thresholds), the mode values' storage and defaults, the store
  bytes, the page set per mode pair, the fixed map per mode, Learn partners (unit tests next to `tests/test_io_mix.py`,
  `test_mixer_page.py`, `test_usb_monitor.py`); the pages and a learned CC across a mode switch on the snapshot emulator.
- Unit (RAM image, file 7 writes only): an existing Mono unit unchanged after the update; Stereo pages and values; a mode switch and
  back keeps both modes' settings across a reboot; a CC sweep on a stereo control at ~200 CCs a second with no hang; a learned CC
  driving its partner after a mode switch. Sound needs a loopback; screenshots and level codes otherwise.

## Left to the builder

- The IDs, the store bytes and the setting names.
- The page-count mechanism (above), the balance column's drawing, the label text that fits.
- Where the partner table lives (generated by `tools/features/*.py` at build time, as the other tables).

## Decisions log (2026-12-01, the user)

- Mono and Stereo both first-class; one MIDI map for both, each CC driving the matching control.
- Each mode keeps its own settings.
- Separate mode switches for the Output and Input Mixers.
- Per-source balance (no output balance, no Balance page).
- MIDI Learn follows the partner in the other mode (confirmed); balances have no mono partner (the user, after the review).
- Balance in 1 dB cut steps, 0..122, C = 61, the far ends Off.
- A mixer-map CC while that mixer is Off changes the settings of the mode it was last in, silently.
- Under Omni the mixer map stays on for channels 3..6.
- A click on an Input Mixer mode switch is acceptable (check on the unit; revisit only if bad).
