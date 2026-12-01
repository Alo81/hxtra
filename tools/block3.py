#!/usr/bin/env python3
"""block3.py - the room the DSP features share in Block 3, and where each one's code goes in it.

usage: block3.py    (prints the room for each NAM slot count and each feature's cost)

The DSP features' code (the Metronome's kernel, the FX Loop gate, the GR meter's wrapper) all goes in one room of Block 3:
between NAM A2 Lite's slots and its cold code (tools/sharc/nam_multi.py Layout), or, with no NAM, all of Block 3 from B3 to the
cold code's end. place() packs the features that are on from the top of the room down, in FEATURES order: each one's code from
an even 48-bit address, its data right under it, the next feature under a whole instruction pair. So a feature takes cost()
words whatever else is on, and a selection fits when their costs add up to room() at most: the web setup page checks that with
the numbers tools/m4cache.py writes.

HX_NAM_SLOTS: how many NAM blocks play at once, 3, 2, 1 or 0 (no NAM A2 Lite at all); unset, the most that leave room for the
features that are on (HX_GR=1 alone: 2).

HX_COLD_MOVE=1 (tools/patch_coldmove.py) frees a run of stock code in Block 0 (B0: 336 instructions) by moving it to DDR2: the
features that are on put their code there, largest first while it has room (b0_place), and keep only their data in Block 3
(their cost there: cost_in()). The copy takes the top of the DDR2 code room (COLD_DDR2), so the features' control code packs
under it.
"""
import functools
import importlib
import importlib.util
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, os.path.join(SCRIPT_DIR, 'sharc'))

import nam_multi
import patch_coldmove

VAR = 'HX_NAM_SLOTS'
SLOTS = (3, 2, 1, 0)
# (switch, the tool whose dsp_size() gives its (data words, instructions)), from the top of the room down
FEATURES = (('HX_CLICK', 'patch_click'), ('HX_FX_GATE', 'patch_gate'), ('HX_GR', 'patch_comp'), ('HX_USB_MONITOR', 'patch_usbmon'),
            ('HX_GATE_SC', 'patch_sidechain'))


COLD = patch_coldmove.FLAG
B0 = (patch_coldmove.SPAN[0], patch_coldmove.SPAN[1] + 1)      # [lo, hi) 48-bit addresses freed by the move, lo even


def b0_place(env=os.environ):
    """{feature: its code's 48-bit address in B0} with HX_COLD_MOVE: the features on, largest code first, each from an even
    instruction while B0 has room for it."""
    if not env.get(COLD):
        return {}
    out, at = {}, B0[0]
    for f in sorted(on(env), key=lambda f: (-size(f)[1], [g for g, _ in FEATURES].index(f))):
        n = size(f)[1] + (size(f)[1] & 1)
        if at + n <= B0[1]:
            out[f], at = at, at + n
    return out


def cost_in(flag, env=os.environ):
    """The Block 3 words the feature takes in the build env describes: cost(), or its data alone when its code is in B0."""
    return 3 * -(-size(flag)[0] // 3) if flag in b0_place(env) else cost(flag)


def nw(pm):
    """The normal-word address of Block 3's 48-bit address pm (even)."""
    return nam_multi.NW3 + (pm - nam_multi.NW3) * 3 // 2


def pm_at(n):
    """The even 48-bit address at or under normal word n."""
    pm = nam_multi.NW3 + (n - nam_multi.NW3) * 2 // 3
    return pm - (pm & 1)


@functools.lru_cache(maxsize=None)
def size(flag):
    """(data words, instructions) of the feature's DSP code."""
    return importlib.import_module(dict(FEATURES)[flag]).dsp_size()


def cost(flag):
    """The words the feature takes: its code in whole instruction pairs, its data in whole pairs' worth (3 words)."""
    n_dm, n_pm = size(flag)
    return 3 * -(-n_pm // 2) + 3 * -(-n_dm // 3)


def kernel(unit, slots):
    """build.py's kernel command for `slots` NAM slots (none for 0)."""
    spec = importlib.util.spec_from_file_location('hxtra_build', os.path.join(SCRIPT_DIR, '..', 'build.py'))
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    return build.kernel(unit, slots)


@functools.lru_cache(maxsize=None)
def layout(slots):
    """nam_multi's Layout of build.py's HX Stomp kernel with `slots` slots."""
    return nam_multi.layout(kernel('HX_Stomp', slots)[1:])


@functools.lru_cache(maxsize=None)
def room(slots):
    """[lo, hi): the normal words the features may take beside `slots` NAM slots, hi at an even instruction."""
    if slots == 0:
        return nam_multi.B3, nw(pm_at(nam_multi.COLD_END))
    lay = layout(slots)
    return lay.b3_to, lay.cold_nw


def words(slots):
    lo, hi = room(slots)
    return hi - lo


def on(env=os.environ):
    return [f for f, _ in FEATURES if env.get(f)]


def fits(slots, flags):
    return sum(cost(f) for f in flags) <= words(slots)


def slots(env=os.environ):
    """The NAM slot count of the build env describes: HX_NAM_SLOTS, else the most that leave room for the features on."""
    want, raw = on(env), env.get(VAR)
    need = sum(cost_in(f, env) for f in want)
    if raw:
        if raw not in [str(s) for s in SLOTS]:
            raise SystemExit(f'{VAR} is one of {", ".join(map(str, SLOTS))}, not {raw!r}')
        if need > words(int(raw)):
            raise SystemExit(f'{" + ".join(want)} take {need} words of Block 3; {raw} NAM slots leave {words(int(raw))}')
        return int(raw)
    for s in SLOTS:
        if need <= words(s):
            return s
    raise SystemExit(f'{" + ".join(want)} take {need} words of Block 3, more than it has ({words(0)})')


def place(flag, env=os.environ):
    """(DM base, PM base) of the feature's DSP code in the build env describes, the feature on whether env has it or not."""
    env = {**env, flag: '1'}
    s = slots(env)
    lo, top = room(s)
    b0 = b0_place(env)
    for f, _ in FEATURES:
        if not env.get(f):
            continue
        n_dm, n_pm = size(f)
        if f in b0:                         # its code in B0, its data at the top of what is left
            dm = top - cost_in(f, env)
            if dm < lo:
                raise SystemExit(f"{f}'s data ({n_dm} words) does not fit beside {s} NAM slots: {dm:#x} < {lo:#x}")
            if f == flag:
                return dm, b0[f]
            top = dm
            continue
        pm = pm_at(top) - n_pm - (n_pm & 1)
        dm = nw(pm) - n_dm
        if dm < lo:
            raise SystemExit(f'{f}\'s DSP code ({n_dm} words, {n_pm} instructions) does not fit beside {s} NAM slots: '
                             f'{dm:#x} < {lo:#x}')
        if f == flag:
            return dm, pm
        top = top - cost(f)
    raise KeyError(flag)


# Control code in DDR2. A primitive's control function runs when a parameter changes, never per sample, so its speed hardly matters
# and it need not take Block 3: the ADSP-21469 runs 48-bit ISA code from DDR2 (bank 0, ISA at normal-word logical addresses
# 0x200000..0x5fffff; ADSP-214xx HWR rev 1.1, 4-44..4-48 and 4-91) [verified on unit, ddr2-ctrl-test: CTRL_80 at 0x21a000].
# On the x16 DDR2 instruction L is the three 16-bit units from 3L, least significant first, and data word D the two from 2D, low
# half first, so the code of an even L loads as the 32-bit data words pack_init_l48 makes, from data word 3L/2 (ddr2_ldr).
# The room: data words from NAM's DDR2 tables' end (nam_multi.DDR2, the same for every slot count) to Heap 4 (nam_multi.DDR2_END),
# which nothing in the stock firmware names (patch_amp.HEAP6_MOVED ends below it). A feature's dsp_ctrl_size() is the instructions
# of its control sections; ctrl_place() packs the features that are on from the bottom of the room up, in FEATURES order, each
# from an even instruction.
CTRL_DM_LO = 0x324ce6                   # nam_multi's ddr2_to, checked by tests/test_block3.py
CTRL_PM_LO = -(-CTRL_DM_LO * 2 // 3) + (-(-CTRL_DM_LO * 2 // 3) & 1)
CTRL_PM_HI = nam_multi.DDR2_END * 2 // 3 // 2 * 2
DDR2_ISA = (0x200000, 0x600000)          # the normal-word logical addresses that are 48-bit ISA in DDR2
COLD_DDR2 = CTRL_PM_HI - (B0[1] - B0[0])  # HX_COLD_MOVE's copy of the run: the top of the room (even: both ends are)


def ddr2_ldr(addr, words):
    """LDR blocks that load instructions `words` to run from DDR2 at the even ISA address addr."""
    assert addr % 2 == 0 and CTRL_PM_LO <= addr and addr + len(words) <= CTRL_PM_HI, f'DDR2 code at {addr:#x}'
    import patch_amp as pa
    return pa.pack_init_l32(addr * 3 // 2, pa.pack_init_l48(0, words)[3:])


def inject(e2, ldr_words):
    """patch_amp.inject_sharc_ldr_blocks(e2, ldr_words), but the tag-5 blocks inside B0 are written into the stock block that
    loads B0 (patch_coldmove.write_in_place): HX_COLD_MOVE left that block's words dead, so a feature's code there costs Entry 2
    nothing. Refused unless the move is in e2."""
    import struct
    import patch_amp as pa
    rest, pm, i = [], {}, 0
    while i < len(ldr_words):
        tag, cnt, addr = ldr_words[i:i + 3]
        n = {5: ((cnt + 1) & ~1) * 3 // 2, 4: cnt, 3: (cnt + 1) // 2, 6: cnt * 2, 10: cnt, 9: cnt}.get(tag, 0)
        if tag == 5 and B0[0] <= addr and addr + cnt <= B0[1]:
            b = struct.pack('<%dI' % n, *ldr_words[i + 3:i + 3 + n])
            pm.update((addr + k, int.from_bytes(b[6 * k:6 * k + 6], 'little')) for k in range(cnt))
        else:
            rest += ldr_words[i:i + 3 + n]
        i += 3 + n
    if pm:
        if not patch_coldmove.applied(e2):
            raise SystemExit(f'code for {min(pm):#x}..{max(pm):#x} (B0) in an image without the {COLD} move')
        e2 = patch_coldmove.write_in_place(e2, pm=pm)
    return pa.inject_sharc_ldr_blocks(e2, rest)


def in_ddr2(sec):
    """Whether an assembled section is code for DDR2."""
    return sec.kind == 'pm' and DDR2_ISA[0] <= sec.addr < DDR2_ISA[1]


def ldr(secs):
    """LDR blocks for assembled sections: internal code (tag 5) and data (tag 4, or a zero fill), DDR2 code by ddr2_ldr."""
    import patch_amp as pa
    out = []
    for s in secs:
        if in_ddr2(s):
            out += ddr2_ldr(s.addr, s.words)
        else:
            out += (pa.pack_init_l48 if s.kind == 'pm' else pa.pack_init_l32)(s.addr, s.words)
    return out


@functools.lru_cache(maxsize=None)
def ctrl_size(flag):
    """The instructions of the feature's control code in DDR2 (0 for a feature with none there)."""
    f = getattr(importlib.import_module(dict(FEATURES)[flag]), 'dsp_ctrl_size', None)
    return f() if f else 0


def ctrl_place(flag, env=os.environ):
    """The ISA address of the feature's DDR2 control code in the build env describes, the feature on whether env has it or not."""
    env = {**env, flag: '1'}
    at = CTRL_PM_LO
    for f, _ in FEATURES:
        if not env.get(f):
            continue
        n = ctrl_size(f)
        if env.get(COLD) and at + n > COLD_DDR2:
            raise SystemExit(f"{f}'s control code reaches HX_COLD_MOVE's copy in DDR2 ({at + n:#x} > {COLD_DDR2:#x})")
        if f == flag:
            return at
        at += n + (n & 1)
    raise KeyError(flag)


def ctrl_used(env=os.environ):
    """The DDR2 control instructions of the features on, each from an even one."""
    return sum(n + (n & 1) for n in (ctrl_size(f) for f in on(env)))


def main():
    for s in SLOTS:
        lo, hi = room(s)
        print(f'{s} NAM slot{"s" * (s != 1)}: {hi - lo} words ({lo:#x}..{hi:#x})')
    for f, _ in FEATURES:
        print(f'{f}: {cost(f)} words ({size(f)[0]} data, {size(f)[1]} instructions)')


if __name__ == '__main__':
    main()
