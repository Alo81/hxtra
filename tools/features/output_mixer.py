"""Output Mixer levels, one setting a crosspoint, shown on the Mixer page (tools/features/mixer_page.py): how much of each bus source (A L, A R:
the Main bus; B L, B R: the Send bus) each output jack channel (Main L/R, Send L/R, the phones' L/R) plays, Off or -60..+12 dB
in 1 dB steps. 24 settings, and each output's own level; their defaults are stock routing (tools/patch_usbmon.py MIX_STOCK). They act while
Mixer > Output Mixer is On (tools/features/io_mixer.py), and the Volume knob still turns every jack after them.

src/m4/usb_monitor.s sends each level to the DSP as a level code on USB Input Trim (tools/patch_usbmon.py level_code: the value
of a setting is its step, 0 silence, n n - 61 dB), all of them with each send of path A's destination (a preset load, a boot)
and again when one turns. Built with HX_IO_MIX, from a checkout only (WEB False), as io_mixer.
docs/research/features/io-mixer.md, "The Mixer page"."""
from features import Setting

FLAG = 'HX_IO_MIX'
WEB = False
MENU = False                        # shown on the Mixer page (tools/features/mixer_page.py)
ORDER = 102                         # after io_mixer (101)
TITLE = 'Output Mixer'

DESTS = (('main_l', b'Main L'), ('main_r', b'Main R'), ('send_l', b'Send L'), ('send_r', b'Send R'),
         ('phones_l', b'Phones L'), ('phones_r', b'Phones R'))      # patch_usbmon.MIX_DESTS, in its order
SOURCES = (('a_l', b'A Left'), ('a_r', b'A Right'), ('b_l', b'B Left'), ('b_r', b'B Right'))     # patch_usbmon.MIX_SOURCES
STEP_0DB, STEPS = 61, 74            # patch_usbmon.STEP_0DB, STEPS: value n is n - 61 dB, 0 silence
VALUES = (b'Off',) + tuple(b'%+d dB' % (n - STEP_0DB) if n != STEP_0DB else b'0 dB' for n in range(1, STEPS))
STOCK = {'main_l': 'a_l', 'main_r': 'a_r', 'send_l': 'b_l', 'send_r': 'b_r', 'phones_l': 'a_l', 'phones_r': 'a_r'}   # MIX_STOCK

# MIDI: Off, or the first of 24 consecutive CCs, one a level in SETTINGS order, its value 0..127 scaled to Off..+12 dB. MIDI receive
# keeps 0..3, 32 and 49..81 for global functions, and long press drives 20..24 (FS6..FS10), so the 24-CC windows are 82.. and 104..
N_CCS = 38                          # the 24 levels, the 6 outputs' own levels, then the Input Mixer's 8
CC_FIRST = (None, 82, 90)
def level(key, label, default):
    """A level: a knob press resets it, and at its default toggles 0 dB <-> Off."""
    return Setting(key, label, VALUES, default=default, press=0 if default else STEP_0DB)


SETTINGS = tuple(level(f'{d}_{s}', head + b'\n' + tail, STEP_0DB if STOCK[d] == s else 0)
                 for d, head in DESTS for s, tail in SOURCES) + (
    Setting('cc', b'Mixer\nMIDI CCs', (b'Off',) + tuple(b'CC %d-%d' % (c, c + N_CCS - 1) for c in CC_FIRST[1:])),) + tuple(
    level(f'{d}_level', head + b'\nLevel', STEP_0DB) for d, head in DESTS)      # each output's own level, on its whole mix


def apply(p):
    if 'io_mixer' not in p.values:
        raise SystemExit('output_mixer: its levels need io_mixer (HX_IO_MIX) and USB monitoring (HX_USB_MONITOR)')
