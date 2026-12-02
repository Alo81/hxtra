"""Mixer page: the I/O mixer's own screen, Global Settings' Mixer section (docs/research/features/mixer-screen.md). Its first page
holds the stock-drawn switches (Output Mixer, Input Mixer, MIDI CCs); PAGE> then steps through a page for each output (Main L,
Main R, Send L, Send R, Phones L, Phones R) and each side of the Input block, round to the first again, which src/m4/mixer_page.s
draws itself over the whole screen: every output's levels as small faders on top, the shown one lit, and below them Knobs 1..3
and the Lower Knob's four sources, the Upper Knob the output's own level, each stepped as a stock setting is; a knob's press
resets its level or, at its default, toggles 0 dB <-> Off. Global Settings left in the Mixer opens at Ins/Outs again. The levels
are output_mixer's and input_mixer's settings, so their storage, the DSP sends and MIDI are as before. Built with HX_IO_MIX,
from a checkout only (WEB False)."""
from features import Setting
from features import output_mixer as om, input_mixer as im

FLAG = 'HX_IO_MIX'
WEB = False
ORDER = 104                         # after input_mixer (103)
TITLE = 'Mixer'
PAGES = (('io_mixer.on', 'input_mixer.on', 'output_mixer.cc'), ('mixer_page.learn_clear', 'mixer_page.panel_midi', None)) + ((None, None, None),) * 8
FIRST = 2                           # the section's first page drawn here
SETTINGS = (     # MIDI Learn's Forget All (src/m4/usb_monitor.s ml_dlg_open): a press asks, and OK lets every learned controller go
    Setting('learn_clear', b'Learn\nMIDI', (b'Forget',)),      # MIDI over Learn; 'Forget All' is too wide [verified on unit]
    Setting('panel_midi', b'Panel\nMIDI', (b'Off', b'On')),    # the panel's controls over MIDI (Panel MIDI plan)
)

TURN, TURN_STOCK = 0x28dcf140, bytes.fromhex('38b5 0c46')        # (event, panel): a knob turn; push {r3-r5,lr}; mov r4,r1
KEY, KEY_STOCK = 0x28dcf1ac, bytes.fromhex('70b5 4368')          # (event, panel): a key; push {r4-r6,lr}; ldr r3,[r0,#4]
PAGE, PAGE_STOCK = 0x28dce854, bytes.fromhex('2de9 f047')        # (panel): the section's page paint; push.w {r4-r10,lr}
TOP, TOP_STOCK = 0x28dcf5a8, bytes.fromhex('2de9 f041')          # (fb, view): Global Settings' top view paint (title, strip)
LIST, LIST_STOCK = 0x28dc566c, bytes.fromhex('2de9 f84f')        # (fb, fb): the list views' bottom half paint (the columns)
ENTER, ENTER_STOCK = 0x28dcf43a, 0x28dc5964                     # the Global Settings panel's first-show setup's first call,
# with the view in r2 (0x28dcf40c, before it clears the screen and sets the top view from the section)

COLS = 5                            # Knobs 1..3, the Lower Knob, the Upper Knob
IN_LABELS = (b'Input L', b'Input R', b'Rtn L', b'Rtn R')     # 80 px a column: "Return L" in hx21_regular is 78 [verified on unit]
LABEL_LEN, TITLE_LEN = 12, 24
N_SRC = 4                           # the sources a page, on the bottom half
PAIRS = (b'Main', b'Send', b'Phones', b'In Blk')                 # over each two pages' faders
PAIR_LEN = 8
GREY, WHITE, DIM, BAR = 0xb1b1b1, 0xffffff, 0x303030, 0x3fa9f5
FAINT = 0x6a6a6a                    # the other outputs' names and faders


def pages():
    """[(title, [(setting name or None, label)] * COLS)] for each drawn page."""
    out = []
    srcs = [b'A Left', b'A Right', b'B Left', b'B Right']
    for (d, head), name in zip(om.DESTS, (b'Main L', b'Main R', b'Send L', b'Send R', b'Phones L', b'Phones R')):
        out.append((name, [(f'output_mixer.{d}_{s}', lab) for (s, _), lab in zip(om.SOURCES, srcs)]
                    + [(f'output_mixer.{d}_level', b'Level')]))
    for (side, _), name in zip(im.SIDES, (b'In Block L', b'In Block R')):
        out.append((name, [(f'input_mixer.{side}_{s}', lab) for (s, _), lab in zip(im.SOURCES, IN_LABELS)]
                    + [(None, b'')]))
    return out


# where each thing goes, y counting up from the bottom of the 320x240 screen. Text: x, y, font (1 hx21_regular, 3 hx28_light),
# anchor (3 * row + column: 6 top left, 7 top centre, 8 top right), colour: the bottom labels, the bottom values, the title (the
# output, top left), its own level (top right), a pair's name (the shown pair's, the others'), a group's L or R (the same; x 0:
# mixer_page.s places them). Bars: x, y (their bottom left), w, h, colour: the bottom bars' backs, their lit parts, then the top
# faders' backs, sources' lit parts and output levels' lit parts, each the shown group's then the others'.
def layout():
    xs = (40, 120, 200, 280)
    text = [(x, 112, 1, 7, GREY) for x in xs] + [(x, 90, 3, 7, WHITE) for x in xs] +            [(6, 238, 1, 6, WHITE), (314, 238, 1, 8, WHITE), (0, 214, 1, 7, WHITE), (0, 214, 1, 7, FAINT),
            (0, 146, 1, 7, WHITE), (0, 146, 1, 7, FAINT)]
    back = [(x - 32, 40, 64, 10) for x in xs]
    fader = (0, 152, 5, 38)
    rect = [g + (DIM,) for g in back] + [g + (BAR,) for g in back] +            [fader + (c,) for c in (0x404040, 0x1c1c1c, BAR, 0x505050, WHITE, 0x8a8a8a)]
    return text, rect


def inc(cat, settings, ids):
    """mixer_page.inc: the section, each drawn page's IDs, defaults, press values, labels and title, and the layout."""
    ps = pages()
    assert len(ps) == 2 * len(PAIRS)
    lines = [f'.equ MP_CAT, {cat}', f'.equ MP_FIRST, {FIRST}', f'.equ MP_PAGES, {len(ps)}', f'.equ N_COLS, {COLS}',
             f'.equ N_SRC, {N_SRC}', f'.equ PAIR_LEN, {PAIR_LEN}',
             f'.equ LABEL_LEN, {LABEL_LEN}', f'.equ TITLE_LEN, {TITLE_LEN}',
             f'.equ MAXV, {om.STEPS - 1}', f'.equ STEP_0DB, {om.STEP_0DB}']
    tab = {k: [] for k in ('ids', 'defs', 'press', 'labels', 'titles')}
    tab['pairs'] = ['    .byte ' + ', '.join(str(b) for b in n.ljust(PAIR_LEN, bytes(1))) for n in PAIRS]
    for title, cols in ps:
        assert len(cols) == COLS and len(title) < TITLE_LEN
        tab['titles'].append('    .byte ' + ', '.join(str(b) for b in title.ljust(TITLE_LEN, b'\0')))
        for name, label in cols:
            s = settings[name] if name else None
            if s is not None and s.max != om.STEPS - 1:
                raise SystemExit(f'mixer_page: {name} is not a level')
            tab['ids'].append(f'    .hword {ids[name] if name else 0:#x}')
            tab['defs'].append(f'    .byte {s.default if s else 0}')
            tab['press'].append(f'    .byte {s.press if s and s.press is not None else (s.default if s else 0)}')
            assert len(label) < LABEL_LEN
            tab['labels'].append('    .byte ' + ', '.join(str(b) for b in label.ljust(LABEL_LEN, b'\0')))
    text, rect = layout()
    tab['tgeo'] = [f'    .hword {x}, {y}\n    .byte {f}, {a}, 0, 0\n    .word {c:#x}' for x, y, f, a, c in text]
    tab['rgeo'] = [f'    .hword {x}, {y}, {w}, {h}\n    .word {c:#x}' for x, y, w, h, c in rect]
    for k, body in tab.items():
        lines += [f'.macro MP_{k.upper()}'] + body + ['.endm']
    return '\n'.join(lines) + '\n'


def apply(p):
    if 'output_mixer' not in p.values or 'input_mixer' not in p.values:
        raise SystemExit('mixer_page: it shows output_mixer and input_mixer (HX_IO_MIX)')
    import features
    settings = {f'{features.name(m)}.{s.key}': s for m in (om, im) for s in m.SETTINGS}
    ids = {name: p.id(name) for name in settings}
    um = p.modules['src/m4/usb_monitor.s']
    learn = 'ml_forget' in um.symbols   # MIDI Learn (src/m4/usb_monitor.s), when built: the held setting is the engine's
    held, forget = (p.modules['src/m4/virtual_settings.s']['virt_held'], um['ml_forget'] | 1) if learn else (0, 0)
    m = p.module('src/m4/mixer_page.s', inc={'mixer_page.inc': inc(p.categories['mixer_page'], settings, ids) +
                                                                f'.equ ML_HELD, {held:#x}\n.equ ML_FORGET, {forget:#x}\n'})
    p.chain_entry(TURN, TURN_STOCK, before=m['mp_turn'], after=m['mp_done'])
    p.chain_entry(KEY, KEY_STOCK, before=m['mp_key'], after=m['mp_done'])
    p.chain_entry(PAGE, PAGE_STOCK, after=m['mp_section'])
    p.chain_entry(TOP, TOP_STOCK, after=m['mp_draw_top'])
    p.chain_entry(LIST, LIST_STOCK, after=m['mp_draw'])
    p.chain_bl(ENTER, ENTER_STOCK, before=m['mp_enter'])
