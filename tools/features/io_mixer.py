"""Output Mixer: Global Settings > Mixer > Output Mixer, Off or On. On, each output jack channel (Main L/R, Send L/R, the
phones' L/R) plays its own mix of the two buses the paths end in, A (the Main bus) and B (the Send bus: path B's Output on Send),
as the rows of HX_IO_MIX set it at build time (tools/patch_usbmon.py mix_rows: e.g. HX_IO_MIX='send_l=a_l,b_l;send_r=a_r,b_r').
Off, every jack is stock. The first step of the I/O mixer (docs/research/features/io-mixer.md).

It rides on USB monitoring (HX_USB_MONITOR): src/m4/usb_monitor.s sends the setting inside Path A Out's code (+ 16000 while On),
and src/sharc/io_mix.asm, which tools/patch_usbmon.py builds in after main_send.asm, does the mixing. Built only from a checkout
(WEB False) until the rows can be set on the unit."""
from features import Setting

FLAG = 'HX_IO_MIX'
WEB = False
MENU = False                        # on the Mixer page's first page (tools/features/mixer_page.py), not in Ins/Outs
ORDER = 101
SETTINGS = (
    Setting('on', b'Mixer\nOutput', (b'Off', b'On')),
)


def apply(p):
    if 'usb_monitor' not in p.values:
        raise SystemExit('io_mixer: HX_IO_MIX needs HX_USB_MONITOR (its DSP code and mode word)')
