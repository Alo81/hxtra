"""HXtra's own store (HX_STORE, or any feature that keeps data in it): Globals file 7 of the M4's settings store, which no stock
code writes or deletes, so it survives power-cycles and a return to the stock firmware (which never reads it), and a return to
HXtra finds it again (user decision 2026-11-30; docs/research/m4/settings.md). src/m4/hxtra_store.s keeps the file in RAM:
tagged records (TAGS), loaded in the boot task after the stock settings and written after a settings save job when a put
changed them. Features call hs_get(tag, buf, size) -> length or -1, and hs_put(tag, data, length) -> 0 or -1 (the module's
symbols: p.modules[MODULE]). Not on the web page until a feature that uses it is."""
FLAG = ('HX_STORE', 'HX_IO_MIX')    # a feature that keeps data here adds its flag (the Input Mixer's levels: setting_ids.STORE)
WEB = False
ORDER = 30                          # before the features that call it
MODULE = 'src/m4/hxtra_store.s'
FS, FILE = 0x2821e0fc, 7            # the settings store (0x28de9400) and HXtra's file
OPEN, READ, WRITE, CLOSE = 0x28daaad8, 0x28daa268, 0x28daa368, 0x28daa1e4
MAX = 512                           # bytes of records (a file copy holds up to 5108 bytes with the header)
BOOT_READ1, READ1 = 0x28e206f6, 0x28de9c8c                     # the boot's read of Globals file 1
SAVE_JOB_LIT, SAVE_JOB = 0x28e1ef5c, 0x28e1ee69                # the settings save job's pointer
SECTORS = (0x1ee13 + 0x14 * FILE, 0x1ee13 + 0x14 * (FILE + 1))  # file 7 on the eMMC: hxf_ram.py --writes 1ee9f-1eeb3
TAGS = {1: ('virtual settings', 'the STORE fields of tools/setting_ids.py VIRTUAL, a byte each'),   # tag: (owner, what)
        2: ('usb_monitor', "MIDI Learn: a byte a CC 0..127, the learned level's index + 1 (src/m4/usb_monitor.s ml_cc)")}


def inc():
    return {'store.inc': f'.equ FS, {FS:#x}\n.equ FILE, {FILE}\n.equ MAX, {MAX}\n' +
                         ''.join(f'.equ {n}, {a | 1:#x}\n' for n, a in
                                 (('OPEN', OPEN), ('READ', READ), ('WRITE', WRITE), ('CLOSE', CLOSE)))}


def apply(p):
    m = p.modules.get(MODULE) or p.module(MODULE, inc())    # the virtual settings engine may have built it first
    p.chain_bl(BOOT_READ1, READ1, after=m['hs_load'])
    p.chain_ptr(SAVE_JOB_LIT, SAVE_JOB, after=m['hs_save'])
