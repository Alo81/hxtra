"""Mixer meters: the I/O mixer's live levels as a strip across the top of the screen, over whatever view shows, so the levels stay
in sight while other settings change. Ten meters in five pairs: IN (Main L/R in), RTN (Return L/R in), MAIN, SEND and PHONES out;
each a peak that falls about 13 dB a second, -54..+6 dB over 60 px, green, then yellow from -18 dB, orange from -6 dB, and red
on its last 6 px while it holds a clip (an output at full scale or an input at 1.0, held 1 s); a pair's name turns red with it.
The line under the strip is grey while the DSP's meters arrive, red when none have for 512 frames (about half a second).
The DSP measures them (src/sharc/io_mix.asm X_METER, xi_meter) and sends them in frame words 219..229; src/m4/mixer_meter.s
reads them and draws the strip just before each painted buffer is shown, putting back what was under it before the next paint.
The strip shows at the top while long_press's Meters function (a virtual footswitch, tools/features/long_press.py) has it on,
and at the bottom of the Mixer's own drawn pages (tools/features/mixer_page.py), where the page leaves 30 rows black, always.
Built with HX_IO_MIX, from a checkout only (WEB False)."""
import os

FLAG = 'HX_IO_MIX'
WEB = False
ORDER = 105                         # after long_press (100), whose lp_meters word turns the strip on, and mixer_page (104)

RX_CB_LIT, RX_CB = 0x28da6134, 0x10001095       # the receive callback of the DSP stream (frames of 256 words), as gr.py
SHOW, SHOW_FN = 0x28db80a8, 0x28d98730          # the UI loop's call that shows the buffer it painted (r0 the buffer)
LOCK, LOCK_FN = 0x28db8040, 0x28e24978          # the UI loop's lock before it paints a buffer
GROUPS = ((b'IN', 6, 7), (b'RTN', 8, 9), (b'MAIN', 0, 1), (b'SEND', 2, 3), (b'PHONES', 4, 5))   # name, its L and R meters
BAR_W = 60                          # px a bar: -54..+6 dB
ZERO = 54                           # 0 dB's column
# 5x7 glyphs, a byte a column, bit 0 the top row
FONT = {'A': (0x7C, 0x12, 0x11, 0x12, 0x7C), 'D': (0x7F, 0x41, 0x41, 0x22, 0x1C), 'E': (0x7F, 0x49, 0x49, 0x49, 0x41),
        'H': (0x7F, 0x08, 0x08, 0x08, 0x7F), 'I': (0x00, 0x41, 0x7F, 0x41, 0x00), 'M': (0x7F, 0x02, 0x0C, 0x02, 0x7F),
        'N': (0x7F, 0x04, 0x08, 0x10, 0x7F), 'O': (0x3E, 0x41, 0x41, 0x41, 0x3E), 'P': (0x7F, 0x09, 0x09, 0x09, 0x06),
        'R': (0x7F, 0x09, 0x19, 0x29, 0x46), 'S': (0x46, 0x49, 0x49, 0x49, 0x31), 'T': (0x01, 0x01, 0x7F, 0x01, 0x01)}
DIGITS = ((0x3E, 0x51, 0x49, 0x45, 0x3E), (0x00, 0x42, 0x7F, 0x40, 0x00), (0x42, 0x61, 0x51, 0x49, 0x46),
          (0x21, 0x41, 0x45, 0x4B, 0x31), (0x18, 0x14, 0x12, 0x7F, 0x10), (0x27, 0x45, 0x45, 0x45, 0x39),
          (0x3C, 0x4A, 0x49, 0x49, 0x30), (0x01, 0x71, 0x09, 0x05, 0x03), (0x36, 0x49, 0x49, 0x49, 0x36),
          (0x06, 0x49, 0x49, 0x29, 0x1E))
BENCH_FLAG = 'HX_DDR2_BENCH'        # a test image: src/sharc/ddr2_bench.asm's cycle counts in place of the names and L bars
GREEN, YELLOW, ORANGE, RED = 0x3fd24a, 0xf5d000, 0xff8a00, 0xff2020
UNLIT, TICK, SEP, WHITE = 0x262626, 0x707070, 0x505050, 0xffffff
STALE = 0xa01010                    # the line under the strip while nothing comes from the DSP


def rgb565(c):
    """0xRRGGBB as the LCD's 16-bit pixel: blue in bits 11..15, red in bits 0..4 (image_store.pixel_rgb; on the unit the
    RGB order's red showed blue)."""
    return ((c << 8) & 0xf800) | ((c >> 5) & 0x07e0) | ((c >> 19) & 0x1f)


def label_columns(name):
    """BAR_W bytes: the name's glyph columns, 6 px a character, then blank."""
    cols = []
    for ch in name.decode():
        cols += list(FONT[ch]) + [0]
    assert len(cols) <= BAR_W, name
    return cols + [0] * (BAR_W - len(cols))


def lit(c):
    return GREEN if c < ZERO - 18 else YELLOW if c < ZERO - 6 else ORANGE if c < ZERO else RED


def inc(toggle, showing=0, bench=False):
    """mixer_meter.inc: the on word's address (0: the module's own), mixer_page's mp_showing (0: none), the groups' meters,
    labels and the bar colours."""
    lines = [f'.equ MM_TOGGLE, {toggle:#x}', f'.equ MM_SHOWING, {showing:#x}', f'.equ MM_BENCH, {int(bool(bench))}',
             '.macro MM_DIGITS', '    .byte ' + ', '.join(str(b) for d in DIGITS for b in d), '.endm', f'.equ N_GRP, {len(GROUPS)}', f'.equ BAR_W, {BAR_W}', f'.equ ZERO, {ZERO}',
             f'.equ C_RED, {rgb565(RED):#x}', f'.equ C_SEP, {rgb565(SEP):#x}', f'.equ C_STALE, {rgb565(STALE):#x}', f'.equ C_WHITE, {rgb565(WHITE):#x}',
             '.macro MM_ORDER', '    .byte ' + ', '.join(str(i) for _, l, r in GROUPS for i in (l, r)), '.endm',
             '.macro MM_LABELS'] + ['    .byte ' + ', '.join(map(str, label_columns(n))) for n, _, _ in GROUPS] + ['.endm']
    lines += ['.macro MM_LIT', '    .hword ' + ', '.join(f'{rgb565(lit(c)):#x}' for c in range(BAR_W)), '.endm']
    lines += ['.macro MM_UNLIT', '    .hword ' + ', '.join(f'{rgb565(TICK if c == ZERO else UNLIT):#x}' for c in range(BAR_W)),
              '.endm']
    return '\n'.join(lines) + '\n'


def toggle_word(p):
    """long_press's lp_meters, or 0 when long_press isn't built."""
    lp = p.modules.get('src/m4/long_press.s')
    return lp['lp_meters'] if lp else 0


def apply(p):
    if 'output_mixer' not in p.values:
        raise SystemExit('mixer_meter: the meters are the I/O mixer\'s (HX_IO_MIX)')
    page = p.modules.get('src/m4/mixer_page.s')
    m = p.module('src/m4/mixer_meter.s', inc={'mixer_meter.inc': inc(toggle_word(p), page['mp_showing'] if page else 0,
                                                                     bool(os.environ.get(BENCH_FLAG)))})
    p.chain_ptr(RX_CB_LIT, RX_CB, before=m['mm_frame'])
    p.chain_bl(LOCK, LOCK_FN, after=m['mm_restore'])
    p.chain_bl(SHOW, SHOW_FN, before=m['mm_show'])
