"""Input Mixer: a Global Settings section of its own. On, the Input blocks' L and R each play a mix of the four inputs (Main L,
Main R, Return L, Return R), whatever their Input select says: one level a crosspoint, Off or -60..+12 dB in 1 dB steps, as the
Output Mixer's (tools/features/output_mixer.py). Off (the default), the Input blocks are stock. Their meters, Level, gate and
Input Sidechain's key all hear the mix.

src/sharc/io_mix.asm wraps the jack readers (tools/patch_usbmon.py); src/m4/usb_monitor.s sends On and each level as level codes
(patch_usbmon.input_code, input_on_code) with the Output Mixer's, on each send of path A's destination and again on a turn.
Built with HX_IO_MIX, from a checkout only (WEB False). On is a main-store field; the levels are bytes of HXtra's own store
(tools/features/hxtra_store.py, which HX_IO_MIX builds in; tools/setting_ids.py STORE and MOVED). docs/research/features/io-mixer.md,
"Input Mixer"."""
from features import Setting
from features.output_mixer import STEP_0DB, level

FLAG = 'HX_IO_MIX'
WEB = False
MENU = False                        # shown on the Mixer page (tools/features/mixer_page.py)
ORDER = 103                         # after output_mixer (102)
TITLE = 'Input Mixer'

SIDES = (('l', b'In Blk L'), ('r', b'In Blk R'))                    # patch_usbmon.IN_SIDES
SOURCES = (('main_l', b'Input L'), ('main_r', b'Input R'), ('return_l', b'Return L'), ('return_r', b'Return R'))  # IN_SOURCES:
# the keys keep the stock Input block's names (Main L/R); the unit's jacks, and these labels, say Input
STOCK = {'l': 'main_l', 'r': 'main_r'}

SETTINGS = (Setting('on', b'Mixer\nInput', (b'Off', b'On')),) + tuple(
    level(f'{side}_{src}', head + b'\n' + tail, STEP_0DB if STOCK[side] == src else 0)
    for side, head in SIDES for src, tail in SOURCES)


def apply(p):
    if 'io_mixer' not in p.values:
        raise SystemExit('input_mixer: it needs io_mixer (HX_IO_MIX) and USB monitoring (HX_USB_MONITOR)')
