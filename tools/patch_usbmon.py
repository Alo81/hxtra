#!/usr/bin/env python3
"""patch_usbmon.py - Path A Out's output modes in the DSP (issues #81 and #93): the mode word and the USB Only mode.

usage: patch_usbmon.py <in .hxf | L6IA> <out .hxf | L6IA> [--donor stock.hxf]

The M4 (tools/features/usb_monitor.py) sends the mode inside USB Input Trim, the app parameter usbInGain0_1, after each send of
path A's destination: trim + 1000 * (mode + 1). The app's parameter map hands that float unchanged to its members [99] and [105]
(blob 0's root members 98 and 104), Level gains 0x80, as pid 1. Blob 1 cannot change at all: any edit hangs the unit at boot
(docs/research/sharc/usb-routing.md).
  Entry 2: src/sharc/usb_monitor.asm in Block 3 where tools/block3.py places it; 0x80's control function keeps the mode in USB_MODE
           and hands the trim on, and the Send jacks' writer 0x2aaa writes silence while it is USB Only; src/sharc/main_send.asm
           after it: while it is Main+Snd the Main jacks' writer 0x2aa8 keeps its samples and the phones' writer 0x2aab, which
           runs after the Send writer, adds them into the Send jacks; USB out's writer 0x2aac adds them into USB 3/4.
           With HX_IO_MIX, src/sharc/io_mix.asm after main_send.asm: the Output Mixer, each jack channel a mix of the Main and
           Send buses (mix_rows() reads HX_IO_MIX), while Global Settings > Ins/Outs > Mixer is On (tools/features/io_mixer.py);
           and the Input Mixer: the Input blocks' jack readers, 0x2a94 (Main) and 0x2a97 (Return), entering it, each after the
           reader it had before (input_chain(): Input Sidechain's wrapper with HX_GATE_SC, which patch_sidechain.py installs first).
           With HX_POLY_IDLE too, io_mix.asm's //POLY lines: the Poly engine's process (primitive 0x9c4e) entering ENTRY_9C4E,
           which holds its frame countdown while the M4 says every Poly-engine block is bypassed (poly_code(); tools/features/poly_idle.py).
"""
import argparse
import os
import re

import block3
import nam_multi
import patch_amp as pa

SHARC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'sharc')
ASM, MAIN_ASM, MIX_ASM = (os.path.join(SHARC, f) for f in ('usb_monitor.asm', 'main_send.asm', 'io_mix.asm'))
BENCH_ASM, BENCH_FLAG = os.path.join(SHARC, 'ddr2_bench.asm'), 'HX_DDR2_BENCH'
FLAG = 'HX_USB_MONITOR'
MODE_MAX = 3                            # 0 Main L/R, 1 Send/USB, 2 USB Only, 3 Main+Snd (DECISIONS.md)
SEND, SEND_PROC = 0x2aaa, 0x8ce36       # the Send jacks' writer and its stock process code
MAIN, MAIN_PROC = 0x2aa8, 0x8ce33       # the Main jacks' writer and its stock process code
PHONES, PHONES_PROC = 0x2aab, 0x8ce30   # the phones' writer and its stock process code
USB_OUT, USB_OUT_PROC = 0x2aac, 0x8ce11 # USB out's writer and its stock process code
POLY_FLAG, POLY, POLY_PROC = 'HX_POLY_IDLE', 0x9c4e, 0x8ea31     # Poly Idle: the Poly engine and its stock process code
GAIN, GAIN_PROC, GAIN_CTRL = 0x80, 0x8d7f5, 0x60f3e2   # the Level gain: process code and control function
JACK, JACK_PROC = 0x2a94, 0x8cdbb       # the Input block's Main jack reader and its stock process code
RETURN, RETURN_PROC = 0x2a97, 0x8cdca   # its Return reader


MIX_FLAG = 'HX_IO_MIX'
MIX_DESTS = ('main_l', 'main_r', 'send_l', 'send_r', 'phones_l', 'phones_r')     # io_mix.asm's rows, in its X_ROWS order
MIX_SOURCES = ('a_l', 'a_r', 'b_l', 'b_r')                                       # A the Main bus, B the Send bus
# the calls between the files, for sizing one alone: a CALL is one instruction wherever it goes
STAND_INS = '\n.equ SEND_VOL, 0\n.equ X_SEND, 0\n.equ X_MAIN, 0\n.equ X_PH, 0\n'


def mix_rows(env=os.environ):
    """HX_IO_MIX's rows, {destination: 4 linear levels in MIX_SOURCES order}, or None when it is unset. Its text is '1' (no row:
    every jack as stock), or rows 'dest=src[:dB],src[:dB];dest=...', e.g. 'send_l=b_l,a_l:-6;send_r=b_r,a_r:-6': a source with
    no dB is at 0 dB, one not named is silent in that row, and a jack with no row stays as the stock writer left it."""
    text = (env.get(MIX_FLAG) or '').strip()
    if not text:
        return None
    rows = {}
    for part in filter(None, (p.strip() for p in ('' if text == '1' else text).split(';'))):
        dest, eq, srcs = part.partition('=')
        dest = dest.strip().lower()
        if not eq or dest not in MIX_DESTS or dest in rows:
            raise SystemExit(f'{MIX_FLAG}: {part!r}: a row is dest=src[:dB],... with dest one of {", ".join(MIX_DESTS)}, once each')
        g = [0.0] * 4
        for src in filter(None, (x.strip() for x in srcs.split(','))):
            name, _, db = src.partition(':')
            name = name.strip().lower()
            try:
                level = 10 ** (float(db) / 20) if db.strip() else 1.0
            except ValueError:
                level = None
            if name not in MIX_SOURCES or level is None or level > 4.0:
                raise SystemExit(f'{MIX_FLAG}: {src!r}: a source is one of {", ".join(MIX_SOURCES)}, its level in dB +12 at most')
            g[MIX_SOURCES.index(name)] = level
        rows[dest] = tuple(g)
    return rows


def _hooks(text, on):
    """text with its //MIX lines live when on."""
    return text.replace('//MIX ', '') if on else text


MIX_JACKS = {'main_l': ('MAIN_BUF', 0, 0), 'main_r': ('MAIN_BUF', 1, 0), 'send_l': ('SEND_BUF', 0, 1),     # (its buffer's
             'send_r': ('SEND_BUF', 1, 1), 'phones_l': ('PHONES_BUF', 0, 2), 'phones_r': ('PHONES_BUF', 1, 2)}      # word, ch, kind)


# the rows' first levels for a jack HX_IO_MIX doesn't name: stock routing (Main and the phones from A, the Send from B)
MIX_STOCK = {'main_l': (1, 0, 0, 0), 'main_r': (0, 1, 0, 0), 'send_l': (0, 0, 1, 0), 'send_r': (0, 0, 0, 1),
             'phones_l': (1, 0, 0, 0), 'phones_r': (0, 1, 0, 0)}
LEVEL_BASE, STEP_0DB, STEPS = 1000000, 61, 74       # io_mix.asm's level codes: step 0 silence, n > 0 n - 61 dB (-60..+12)
PHONES_MODE = len(MIX_DESTS) * len(MIX_SOURCES)     # the crosspoint whose step is the phones' mode: 0 Headphones, 1 the knob
IN_SIDES, IN_SOURCES = ('l', 'r'), ('main_l', 'main_r', 'return_l', 'return_r')     # the Input Mixer's rows and inputs (X_IN)
IN_FIRST = PHONES_MODE + 1                          # its crosspoints: IN_FIRST + 4 side + input
INPUT_ON = IN_FIRST + len(IN_SIDES) * len(IN_SOURCES)   # the crosspoint whose step is Input Mixer On (0 or 1)
OUT_FIRST = INPUT_ON + 1                            # each output's own level: OUT_FIRST + its row (MIX_DESTS order)
POLY_IDLE = OUT_FIRST + len(MIX_DESTS)              # the crosspoint whose step is Poly Idle's flag (HX_POLY_IDLE: io_mix.asm xc_poly)


def level_code(dest, src, db):
    """The value on USB Input Trim that sets one level at run time (io_mix.asm xc_lvl): db None for silence, else -60..+12 whole."""
    step = 0 if db is None else int(db) + STEP_0DB
    if not (db is None or (db == int(db) and 0 < step < STEPS)):
        raise ValueError(f'a level is None or a whole dB -60..+12, not {db!r}')
    return LEVEL_BASE + 128 * (MIX_DESTS.index(dest) * len(MIX_SOURCES) + MIX_SOURCES.index(src)) + step


def input_code(side, src, db):
    """The value that sets one Input Mixer level (io_mix.asm xc_in): side 'l' or 'r', src one of IN_SOURCES, db as level_code's."""
    step = 0 if db is None else int(db) + STEP_0DB
    if not (db is None or (db == int(db) and 0 < step < STEPS)):
        raise ValueError(f'a level is None or a whole dB -60..+12, not {db!r}')
    return LEVEL_BASE + 128 * (IN_FIRST + IN_SIDES.index(side) * len(IN_SOURCES) + IN_SOURCES.index(src)) + step


def output_code(dest, db):
    """The value that sets an output's own level, on its whole row (io_mix.asm xc_out): db as level_code's."""
    step = 0 if db is None else int(db) + STEP_0DB
    if not (db is None or (db == int(db) and 0 < step < STEPS)):
        raise ValueError(f'a level is None or a whole dB -60..+12, not {db!r}')
    return LEVEL_BASE + 128 * (OUT_FIRST + MIX_DESTS.index(dest)) + step


def input_on_code(on):
    """The value that turns the Input Mixer on or off."""
    return LEVEL_BASE + 128 * INPUT_ON + int(bool(on))


def poly_code(idle):
    """The value that holds the Poly engine's analysis (True: every Poly-engine block is bypassed) or lets it run."""
    return LEVEL_BASE + 128 * POLY_IDLE + int(bool(idle))


def phones_code(knob):
    """The value that sets the phones' mode: on the knob as Main (True), or their own Headphones level (False)."""
    return LEVEL_BASE + 128 * PHONES_MODE + int(bool(knob))


def input_chain(env=os.environ):
    """(Main reader, Return reader): what the Input Mixer's wrappers run first, the process addresses their registry entries had
    before it. Input Sidechain (HX_GATE_SC, installed by tools/patch_sidechain.py before this) wraps the Main reader to arm its
    meters; its LDR block comes before this one's, so this one's entry wins and calls Input Sidechain's."""
    if not env.get('HX_GATE_SC'):
        return JACK_PROC, RETURN_PROC
    import patch_sidechain as ps
    dm, pm = block3.place('HX_GATE_SC', env)
    _, syms = pa.sasm.assemble(ps.dsp_asm(dm, pm, block3.ctrl_place('HX_GATE_SC', env)), 'gate_sc.asm')
    return syms['ENTRY_2A94'], RETURN_PROC


def _bench_text():
    """The test image's bench file: HX_BENCH_ASM (e.g. src/sharc/cold_count.asm, tools/sharc/cold_count.py) or ddr2_bench.asm."""
    return open(os.environ.get('HX_BENCH_ASM') or BENCH_ASM).read().replace('\r\n', '\n')


def _mix_text(rows, chain=(JACK_PROC, RETURN_PROC)):
    """io_mix.asm with its rows' records (io_mix.asm, X_ROWS) for rows: every row in use, stock routing where rows has none; the
    Input Mixer's wrappers calling chain (input_chain())."""
    recs = []
    for d in MIX_DESTS:
        buf, ch, kind = MIX_JACKS[d]
        recs.append(f'    .word {buf}, {ch}, 1, {kind}, 0, 0\n'
                    f'    .float {", ".join(repr(float(x)) for x in rows.get(d, MIX_STOCK[d]))}, 1.0')     # output level 0 dB
    text = open(MIX_ASM).read().replace('XM_ROWS', '\n'.join(recs))
    if os.environ.get(BENCH_FLAG):         # a test image: src/sharc/ddr2_bench.asm's timings, called at the end of X_METER
        _, data, code, ddr2 = re.split(r'//@@(?:DATA|CODE|DDR2)\n', _bench_text())
        assert 'X_ROWS_END:\n' in text and '// the control function, at XM_CTRL_BASE' in text
        text = text.replace('X_ROWS_END:\n', 'X_ROWS_END:\n' + data, 1)
        text = text.replace('// the control function, at XM_CTRL_BASE', code + '// the control function, at XM_CTRL_BASE', 1)
        text = text.replace('//BENCH', '') + '\n' + ddr2
    if os.environ.get(POLY_FLAG):
        text = text.replace('//POLY', '')
    return text.replace('XI_CHAIN_2A94', f'{chain[0]:#x}').replace('XI_CHAIN_2A97', f'{chain[1]:#x}')


def dsp_asm(dm, pm, env=os.environ, ctrl=None, chain=None):
    """usb_monitor.asm with its data at dm and its code at pm, main_send.asm's right after each (USB_MODE stays the first word),
    and with HX_IO_MIX io_mix.asm's after main_send.asm's; the control functions in DDR2 from ctrl (default: dsp_ctrl_place());
    the Input Mixer's wrappers calling chain (default: input_chain(env), which places Input Sidechain: a size takes the stock
    readers, the same instructions, as block3.place sizes this file too)."""
    rows = mix_rows(env)
    if env.get(POLY_FLAG) and rows is None:
        raise SystemExit(f'{POLY_FLAG} needs HX_IO_MIX: its flag rides on the Output Mixer\'s level codes')
    ctrl = block3.ctrl_place(FLAG, env) if ctrl is None else ctrl
    um = _hooks(open(ASM).read(), rows is not None)
    for k, v in (('UM_DM_BASE', dm), ('UM_PM_BASE', pm), ('UM_CTRL_BASE', ctrl)):
        um = um.replace(k, f'{v:#x}')
    secs, _ = pa.sasm.assemble(um + STAND_INS, 'usb_monitor.asm')
    n_dm, n_pm = (sum(len(s.words) for s in secs if s.kind == k and not block3.in_ddr2(s)) for k in ('dm', 'pm'))
    n_ctrl = sum(len(s.words) for s in secs if block3.in_ddr2(s))
    main_pm = pm + n_pm + (n_pm & 1)    # from an even instruction, as each Block 3 feature starts
    ms = _hooks(open(MAIN_ASM).read(), rows is not None).replace('SM_DM_BASE', f'{dm + n_dm:#x}').replace('SM_PM_BASE', f'{main_pm:#x}')
    if rows is None:
        return um + '\n' + ms
    secs, _ = pa.sasm.assemble(um + '\n' + ms + STAND_INS.replace('.equ SEND_VOL, 0\n', ''), 'main_send.asm')
    dm_end, pm_end = (max(s.addr + len(s.words) for s in secs if s.kind == k and not block3.in_ddr2(s)) for k in ('dm', 'pm'))
    xm = _mix_text(rows, input_chain(env) if chain is None else chain)
    for k, v in (('XM_DM_BASE', dm_end), ('XM_PM_BASE', pm_end + (pm_end & 1)), ('XM_CTRL_BASE', ctrl + n_ctrl + (n_ctrl & 1))):
        xm = xm.replace(k, f'{v:#x}')
    return um + '\n' + ms + '\n' + xm


def _assembled():
    secs, syms = pa.sasm.assemble(dsp_asm(nam_multi.B3, nam_multi.NW3, ctrl=block3.CTRL_PM_LO, chain=(JACK_PROC, RETURN_PROC)),
                                  'usb_monitor.asm')
    return secs


def dsp_size():
    """(data words, instructions) in Block 3 of usb_monitor.asm and main_send.asm (and io_mix.asm with HX_IO_MIX), the
    instructions between them that even each one's start counted."""
    secs = [s for s in _assembled() if not block3.in_ddr2(s)]
    pm = sorted((s for s in secs if s.kind == 'pm'), key=lambda s: s.addr)
    assert all(b.addr >= a.addr + len(a.words) for a, b in zip(pm, pm[1:])), "the files' code in order, none overlapping"
    return sum(len(s.words) for s in secs if s.kind == 'dm'), max(s.addr + len(s.words) for s in pm) - min(s.addr for s in pm)


def dsp_ctrl_size():
    """The instructions of the control functions in DDR2 (tools/block3.py ctrl_place), the one that evens X_CTRL's start counted."""
    ctrl = sorted((s for s in _assembled() if block3.in_ddr2(s)), key=lambda s: s.addr)
    return ctrl[-1].addr + len(ctrl[-1].words) - ctrl[0].addr


def dsp_place():
    """(DM base, PM base) of usb_monitor.asm (tools/block3.py)."""
    return block3.place(FLAG)


def mode_word(env=os.environ):
    """USB_MODE's DM address in the build env describes: the word the output writers' wrappers read."""
    dm, pm = block3.place(FLAG, env)
    _, syms = pa.sasm.assemble(dsp_asm(dm, pm, env), 'usb_monitor.asm')
    return syms['USB_MODE']


def patch_dsp(l6ia_bytes, log=print):
    """Entry 2: the DSP code at dsp_place(); the Send, Main, phones and USB out writers' process functions and the gain's control
    function entering it."""
    dm, pm = dsp_place()
    secs, syms = pa.sasm.assemble(dsp_asm(dm, pm), 'usb_monitor.asm')
    entries = pa.l6ia.parse(l6ia_bytes)
    e2 = l6ia_bytes[entries[2]['payload_off']: entries[2]['payload_off'] + entries[2]['payload_len']]
    ldr = block3.ldr(secs)
    for sec in secs:
        where = 'DDR2 ISA' if block3.in_ddr2(sec) else sec.kind.upper()
        log(f"[+] Entry 2: USB monitor {len(sec.words)} {'instructions' if sec.kind == 'pm' else 'words'} @ {where} {sec.addr:#x}")
    ldr += pa.wrap_primitive(e2, f'{SEND:#x}:{SEND_PROC:#x}', syms['ENTRY_2AAA'])
    ldr += pa.wrap_primitive(e2, f'{MAIN:#x}:{MAIN_PROC:#x}', syms['ENTRY_2AA8'])
    ldr += pa.wrap_primitive(e2, f'{PHONES:#x}:{PHONES_PROC:#x}', syms['ENTRY_2AAB'])
    ldr += pa.wrap_primitive(e2, f'{USB_OUT:#x}:{USB_OUT_PROC:#x}', syms['ENTRY_2AAC'])
    ctrl = syms['X_CTRL'] if 'X_CTRL' in syms else syms['CTRL_80']     # with the Output Mixer, its bit comes off first
    ldr += pa.wrap_primitive(e2, f'{GAIN:#x}:{GAIN_PROC:#x}', syms['ENTRY_80'], (GAIN_CTRL, ctrl))
    if 'ENTRY_2A94' in syms:                # the Input Mixer: its entries replace any earlier wrapper's, which they call
        ldr += pa.wrap_primitive(e2, f'{JACK:#x}:{JACK_PROC:#x}', syms['ENTRY_2A94'])
        ldr += pa.wrap_primitive(e2, f'{RETURN:#x}:{RETURN_PROC:#x}', syms['ENTRY_2A97'])
    if 'ENTRY_9C4E' in syms:                # Poly Idle (HX_POLY_IDLE)
        ldr += pa.wrap_primitive(e2, f'{POLY:#x}:{POLY_PROC:#x}', syms['ENTRY_9C4E'])
    if os.environ.get(BENCH_FLAG) and '//@@ENTRIES ' in _bench_text():     # cold_count: JUMPs to its stubs over stock entries
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sharc'))
        import importlib                    # a test image only (HX_DDR2_BENCH): the web page never builds one, so it
        cold_count = importlib.import_module('cold_count')     # needn't fetch cold_count.py (tests/test_web_build.py)
        ldr += cold_count.entry_blocks(_bench_text(), syms)
        log('[+] Entry 2: cold_count stubs at ' + _bench_text().split('//@@ENTRIES ')[1].split('\n')[0])
    if os.environ.get(BENCH_FLAG) and '//@@HOOKS ' in _bench_text():       # entry_count: any movable first instruction
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sharc'))
        import importlib
        entry_count = importlib.import_module('entry_count')
        ldr += entry_count.entry_blocks(_bench_text(), syms)
        log('[+] Entry 2: entry_count stubs at %d entries' % _bench_text().split('//@@HOOKS ')[1].split('\n')[0].count(':'))
    if os.environ.get(BENCH_FLAG) and '//@@MOVE ' in _bench_text():        # move_cold: a stock run moved to DDR2, traps behind
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sharc'))
        import importlib
        move_cold = importlib.import_module('move_cold')
        ldr += move_cold.move_blocks(_bench_text(), syms)
        log('[+] Entry 2: move_cold moved ' + _bench_text().split('//@@MOVE ')[1].split()[0] + f" to DDR2 {syms['MS_NEW']:#x}")
    log(f"[+] Entry 2: the mode word is DM {syms['USB_MODE']:#x}")
    new, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {2: pa.l6ia.swap32(block3.inject(e2, ldr))})
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    pa.save_l6ia_to_any(patch_dsp(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
