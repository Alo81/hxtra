"""USB Monitor: Global Settings > Ins/Outs > Path A Out picks where path A's Output block goes: Main L/R (stock), Send/USB (the
Send bus: the Send jacks and USB 3/4 to the computer), USB Only (USB 3/4 alone, the Send jacks silent) or Main+Snd (Main L/R, and
the Send bus too, on top of what goes there already: issue #93). With Send/USB or USB Only a DAW records and monitors the processed
sound while Main and the phones play only what it sends back on USB 1/2: software monitoring (issue #81). The stock firmware lets only path B reach the Send bus, and only by moving its merge to the end.

src/m4/usb_monitor.s owns the function that sends a path's destination to the DSP: it sends Send for path A's Main, and after it
the setting inside USB Input Trim (trim + 1000 * (mode + 1)), which src/sharc/usb_monitor.asm takes back out into its mode word
(tools/patch_usbmon.py; USB Only silences the Send jacks' writer, Main+Snd adds Main into the Send jacks' words). A preset saved meanwhile holds Send for path A, which a stock unit refuses on load, leaving path
A on Main. A turn or a reset of the setting sends path A's destination again at once. A checkbox in the web page's DSP features
(WEB 'dsp': its DSP code takes Block 3 room, tools/block3.py) and HX_USB_MONITOR for build.py."""
import struct

from features import Setting
from features import hxtra_store as hs
import patch_menu as pm

FLAG = 'HX_USB_MONITOR'
WEB = 'dsp'
MENU = 'Ins/Outs'
SETTINGS = (     # Ins/Outs' last empty slot; a label's last line shows on top
    Setting('path_a', b'Out\nPath A', (b'Main L/R', b'Send/USB', b'USB Only', b'Main+Snd')),
)

SEND_FN = 0x28df5760                # (ctx, app, path, value): a path's destination to the DSP, after 0x28e002a8's range check
SEND_FN_STOCK = bytes.fromhex('f0b5 85b0')          # push {r4-r7, lr}; sub sp, #0x14
CHANGED = 0x28dceb30                # (view, ID): the Global Settings slot repaint after a change, stock or virtual
CHANGED_STOCK = bytes.fromhex('70b5 1029')          # push {r4-r6, lr}; cmp r1, #0x10
PAGE = 0x28dce854                   # (view): the Global Settings page repaint, as after a click's reset
PAGE_STOCK = bytes.fromhex('2de9 f047')             # push.w {r4-r10, lr}


MIDI_CC_CALL, CONTROLLERS_CC = 0x28d9b91a, 0x28dde408     # MIDI receive's one call for a CC not kept for a global function
EXP_CALL = 0x28d947fe       # the EXP pedals' listener (key queue class 6, codes 0/1): its tail call CONTROLLERS_CC(table, 1/2, -, 0..1)
DLG_PAINT_CALL, DLG_CLOSE = 0x28dcc6ee, 0x28d967b0      # the confirmation dialog's paint, for a kind it does not know
DLG_OK_CALL, DLG_DONE = 0x28dcc4f2, 0x28d9625c          # the dialog's OK, after the kind's action


VIRT = 'src/m4/virtual_settings.s'
PANEL_MODULE = 'src/m4/panel_midi.s'


def io_mix_inc(mixer, store, virt=None, pm_cc=None):
    """io_mix.inc: IO_MIX, and LEARN (MIDI Learn, with the mixer, HXtra's store and the virtual settings engine) with the store's
    hs_get, hs_put and hs_data and the engine's virt_held and virt_pos; pm_cc (Panel MIDI's function, src/m4/panel_midi.s) turns on
    PANEL with MIDI Learn."""
    learn = bool(store and virt)
    s, v = (store, virt) if learn else ({}, {})
    panel = learn and pm_cc is not None
    return (f'.equ IO_MIX, {int(mixer)}\n.equ LEARN, {int(learn)}\n'
            f".equ HS_GET, {s['hs_get'] | 1 if learn else 0:#x}\n.equ HS_PUT, {s['hs_put'] | 1 if learn else 0:#x}\n"
            f".equ HS_DATA, {s['hs_data'] if learn else 0:#x}\n"
            f".equ PANEL, {int(panel)}\n.equ PM_CC, {pm_cc | 1 if panel else 0:#x}\n"
            f".equ VIRT_HELD, {v['virt_held'] if learn else 0:#x}\n.equ VIRT_POS, {v['virt_pos'] | 1 if learn else 0:#x}\n")


def apply(p):
    hook = p.own_entry(SEND_FN, SEND_FN_STOCK, 'the send of a path\'s destination to the DSP')
    mixer = 'io_mixer' in p.values     # tools/features/io_mixer.py: its setting rides in the mode code
    store = getattr(p, 'modules', {}).get(hs.MODULE) if mixer else None
    virt = getattr(p, 'modules', {}).get(VIRT) if store else None
    virt = virt if virt and 'virt_forget' in virt.symbols else None     # the engine built for MIDI Learn (patch_menu.add_virtual)
    pmod = p.module(PANEL_MODULE) if store and virt else None     # Panel MIDI comes with MIDI Learn
    m = p.module('src/m4/usb_monitor.s', inc={'io_mix.inc': io_mix_inc(mixer, store, virt, pmod['pm_cc'] if pmod else None)})
    p.chain_entry(CHANGED, CHANGED_STOCK, after=m['um_changed'])
    p.chain_entry(PAGE, PAGE_STOCK, after=m['um_page'])
    if mixer:                       # the Output Mixer's MIDI CCs (tools/features/output_mixer.py)
        p.own_call(MIDI_CC_CALL, CONTROLLERS_CC, "MIDI receive's CC to the controller assignments", m['um_midi'])
    if store and virt:              # MIDI Learn: EXP 1/2 too, and the virtual settings' knob presses arm and forget it
        p.own_call(EXP_CALL, CONTROLLERS_CC, "an EXP pedal's move to the controller assignments", m['um_exp'])
        p.cave_put(virt['virt_forget'], struct.pack('<I', m['ml_forget'] | 1), "MIDI Learn's forget, for the virtual settings")
        p.own_call(DLG_PAINT_CALL, DLG_CLOSE, "the confirmation dialog's paint of a kind it does not know", m['ml_dlg_paint'])
        p.own_call(DLG_OK_CALL, DLG_DONE, "the confirmation dialog's OK", m['ml_dlg_ok'])
    a = pm.Asm(p.next())
    a.movw_movt(12, hook.stock | 1)
    a.bw(m['um_send'])
    hook.to(p.add(a.bytes()))
