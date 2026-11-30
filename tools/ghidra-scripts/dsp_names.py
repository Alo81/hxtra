#!/usr/bin/env python3
"""Names for the SHARC (Entry 2) functions, from the firmware's own tables: which models use each primitive.

Each model (Entry 3) names its blob in Entry 4; the blob's composite, with its node tree's overrides, expands to
primitives. Each primitive's registry entry (Entry 2, DM 0x200000) gives its init, control and process functions.
A function is named after the models that use it:
  - prim_9c51_process, with a comment listing every model that uses primitive 0x9c51;
  - Reverb_2395_process when every model using it shares a name prefix after L6SPB_/HD2_/VIC_, or after the first
    model when no more than 3 use it;
  - shared code (one process function for several primitives) gets the first primitive's name, and the comment lists all.
Plus the reset entry and the interrupt handlers (tools/sharc/hotcold.py), and the few entries research has named.

Addresses are short-word (sw), as visa_dis.py prints them: a 48-bit ISA address at its alias 3*A - (A & 0xe0000).

Usage:
    python3 tools/ghidra-scripts/dsp_names.py STOCK.hxf            print the table
    python3 tools/ghidra-scripts/dsp_names.py --apply STOCK.hxf    write it into local/ghidra/proj_dsp (PyGhidra venv;
                                                                   the project must not be open elsewhere)
setup_projects.py applies it when it builds the DSP project. A name you gave by hand is kept.
"""
import collections
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1].parent
for d in ('tools', 'tools/sharc'):
    sys.path.insert(0, str(REPO / d))

import l6ia              # noqa: E402
import patch_amp as pa   # noqa: E402
import entry4_blob as e4b  # noqa: E402

REGISTRY = 0x200000      # 8-word entries [id, init_fn, 0, 0, ctrl_fn, process_addr, dm_words, pm_words]
RESET = 0x8ea4f
IRQS = [0x8ca98, 0x8caba, 0x8cacb, 0x8cadc, 0x8caed, 0x8cafe, 0x8cb0f, 0x8ea53, 0x8ed2e]

# Entries research has named: (sw address, name, note).
KNOWN = [
    (0x611ddd, 'generic_store', 'Generic control store: copies the value (R8) and core state (R12) in. registry.md'),
    (0x6100bd, 'store_6100bd', 'Control function: R8/R12 into I4/I5, pid in R4. registry.md'),
    (0x1766f7, 'background_1766f7', 'Background code (outside the block graph), reached from reset. ddr2-speed.md'),
    (0x175961, 'background_175961', 'Background code under background_1766f7, ~160 calls/s on the unit. ddr2-speed.md'),
    (0x17493e, 'graph_17493e', 'The only safe-cold entry called inside the block graph, ~190/s. ddr2-speed.md'),
    (0x173a7f, 'startup_173a7f', 'Called once, at start-up. ddr2-speed.md'),
] + [(a, f'poly_engine_{a:x}', 'Polyphonic pitch engine (the Poly models), reached through function pointers, about '
      '400 calls/s while a Poly model is loaded. ddr2-speed.md')
     for a in (0x1729d5, 0x16f9c2, 0x16e912, 0x16eafa, 0x16f820, 0x17355a)] + [
    (a, f'poly_fft_{a:x}', 'Polyphonic pitch engine: calls the ISA FFT kernels. ddr2-speed.md') for a in (0x16e7b1, 0x16e509)]


def sw(a):
    """A code address as a short-word address: ISA (normal-word, below 0x100000) at its alias."""
    return 3 * a - (a & 0xe0000) if a < 0x100000 else a


def entries(hxf):
    l6, _ = pa.load_l6ia_from_any(hxf)
    parsed = l6ia.parse(l6)
    return l6, parsed


def registry(l6, parsed):
    """{primitive id: (init_fn, ctrl_fn, process_addr)} from Entry 2's tag-4 block at DM 0x200000."""
    import struct
    import visa_dis as vd
    e = parsed[2]
    raw = l6[e['payload_off']:e['payload_off'] + e['payload_len']]
    w = struct.unpack('<%dI' % (len(raw) // 4), raw[:len(raw) // 4 * 4])
    i, out = 384, {}
    while i + 3 <= len(w):
        tag, cnt, addr = w[i:i + 3]
        if tag == 0:
            break
        n = vd._WORDS.get(tag, lambda c: 0)(cnt)
        if tag == 4 and addr == REGISTRY:
            for k in range(0, cnt, 8):
                r = w[i + 3 + k:i + 3 + k + 8]
                if len(r) == 8 and r[0]:
                    out[r[0]] = (r[1], r[4], r[5])
        i += 3 + n
    return out


def model_prims(l6):
    """{primitive id: sorted model names} over every Entry 3 model."""
    e3 = pa.parse_entry3_full(pa.get_entry_swapped(l6, 3))
    raw4 = pa.get_entry_swapped(l6, 4)
    import struct
    w = struct.unpack('<%dI' % (len(raw4) // 4), raw4[:len(raw4) // 4 * 4])
    b0 = e4b.blob(w, 0)
    nblobs = len(e4b.directory(w))
    users = collections.defaultdict(set)
    for m in e3['models']:
        bi = m['blob_index']
        if not 0 < bi < nblobs:
            continue
        b = e4b.blob(w, bi)
        top = e4b.top_type(b)
        prims = set()
        if top is not None:
            prims |= set(e4b.expand_composite_primitives(b0, top)) if 0x600000 <= top < 0x601000 else {top}
        for _slot, tid, _off, _cnt in e4b.nodes(b):
            if tid == 0xffffffff or not tid:
                continue
            prims |= set(e4b.expand_composite_primitives(b0, tid)) if 0x600000 <= tid < 0x601000 else {tid}
        for p in prims:
            users[p].add(m['name'])
    return users


def family(names):
    """A shared prefix of the model names, as an identifier, or None: L6SPB_PolyWham, L6SPB_PolyPitch -> Poly."""
    stems = [re.sub(r'^(L6SPB|HD2|L6|VIC)_', '', n) for n in names]
    p = os.path.commonprefix(stems)
    p = re.sub(r'(Mono|Stereo|St|Mn)$', '', p)
    p = re.sub(r'[^A-Za-z0-9]+$', '', p)
    return p if len(p) >= 4 and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', p) else None


def names(hxf, log=None):
    """{sw address: (name, comment)}."""
    l6, parsed = entries(hxf)
    reg = registry(l6, parsed)
    users = model_prims(l6)
    out = {}
    roles = collections.defaultdict(list)          # sw address -> [(role, prim)]
    for pid, (init, ctrl, proc) in sorted(reg.items()):
        for role, a in (('process', proc), ('ctrl', ctrl), ('init', init)):
            if a and a != 0xffffffff:
                roles[sw(a)].append((role, pid))
    for a, rs in roles.items():
        role, pid = rs[0]
        models = sorted(set().union(*(users.get(p, set()) for _, p in rs)))
        fam = family(models) if models else None
        if not fam and 0 < len(models) <= 3:      # a few unrelated models: name it after the first
            fam = re.sub(r'^(L6SPB|HD2|L6|VIC)_', '', models[0])
            fam = re.sub(r'[^A-Za-z0-9_]', '', fam) or None
        name = f'{fam or "prim"}_{pid:x}_{role}'
        shared = '' if len(rs) == 1 else 'Shared by ' + ', '.join(f'{p:#x} ({r})' for r, p in rs) + '. '
        used = (f'Models ({len(models)}): ' + ', '.join(models[:12]) + (' ...' if len(models) > 12 else '')
                if models else 'No model uses it directly (a core primitive, or used by composites only).')
        out[a] = (name, f'Primitive {pid:#x} {role} (registry). {shared}{used}')
    out[sw(RESET)] = ('reset', 'Reset entry (tools/sharc/hotcold.py RESET).')
    for k, a in enumerate(IRQS):
        out.setdefault(sw(a), (f'irq_{k}', 'Interrupt handler (tools/sharc/hotcold.py IRQS).'))
    for a, n, note in KNOWN:
        old = out.get(a)
        out[a] = (n, note + (f' Also: {old[0]}: {old[1]}' if old else ''))
    if log:
        log(f'  {len(reg)} primitives, {len(users)} used by models; {len(out)} names')
    return out


def apply(prog, table):
    """Name the functions of TABLE in PROG (creating a function where there is none) and put the comment on each.
    A function a person named (source USER_DEFINED) keeps its name."""
    import pyghidra
    from ghidra.app.cmd.function import CreateFunctionCmd
    from ghidra.program.model.listing import CodeUnit
    from ghidra.program.model.symbol import SourceType
    from ghidra.util.task import ConsoleTaskMonitor
    mon, fm, listing = ConsoleTaskMonitor(), prog.getFunctionManager(), prog.getListing()
    space = prog.getAddressFactory().getAddressSpace('sw')     # 16-bit units: getAddress takes a BYTE offset (x2)
    named = kept = missing = 0
    with pyghidra.transaction(prog, 'DSP names'):
        for a, (name, comment) in sorted(table.items()):
            addr = space.getAddress(a * 2)
            if prog.getMemory().getBlock(addr) is None:
                missing += 1
                continue
            f = fm.getFunctionAt(addr)
            if f is None and listing.getInstructionAt(addr) is not None and CreateFunctionCmd(addr).applyTo(prog, mon):
                f = fm.getFunctionAt(addr)
            if f is None:
                missing += 1
                continue
            if f.getSymbol().getSource() == SourceType.USER_DEFINED:
                kept += 1
            else:
                f.setName(name, SourceType.IMPORTED)
                named += 1
            listing.setComment(addr, CodeUnit.PLATE_COMMENT, comment)
    print(f'  DSP names: {named} named, {kept} kept (named by hand), {missing} not code in the project')


def main(argv):
    do_apply = bool(argv) and argv[0] == '--apply'
    argv = argv[1:] if do_apply else argv
    if len(argv) != 1:
        sys.exit(__doc__)
    table = names(argv[0], log=print)
    if not do_apply:
        for a, (n, c) in sorted(table.items()):
            print(f'{a:#08x}  {n:32s} {c}')
        return
    import pyghidra
    from ghidra_util import open_program
    from setup_projects import INSTALL, OUT, DSP_NAME
    pyghidra.start(install_dir=INSTALL)
    with open_program(OUT / 'proj_dsp', 'hxstomp_dsp', '/' + DSP_NAME, save='DSP names', writable=True) as prog:
        apply(prog, table)


if __name__ == '__main__':
    main(sys.argv[1:])
