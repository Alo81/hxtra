"""setup_projects.py: build the two Ghidra projects for a stock HX Stomp 3.80.0 .hxf (docs/tooling.md, "Ghidra").

    python tools/ghidra-scripts/setup_projects.py STOCK.hxf [--svd LPC43xx_43Sxx.svd] [--only m4|dsp]

Writes into $HX_GHIDRA_DIR (default local/ghidra, which git ignores: the projects hold Line 6 code):
  proj/hxstomp.gpr          the M4 app (Entry 0) as an ELF (m4_elf.py), auto-analyzed as ARM Cortex. It has the repo's named
                            addresses as symbols, and the LPC43xx peripheral registers as volatile blocks and labels (--svd:
                            NXP's file, e.g. from github.com/cmsis-svd/cmsis-svd-data, data/NXP/LPC43xx_43Sxx.svd).
  proj_dsp/hxstomp_dsp.gpr  the SHARC boot stream (Entry 2) through the ghidra-sharc extension's LDR loader. It is completed
                            here: the DDR2 VISA code (tag 10, loaded as data) is mapped into code space at sw:0x600000, and a
                            function is made at every entry tools/sharc/hotcold.py's walk finds (reset, the interrupt handlers,
                            the registry's pointers, data-table code pointers, and every CALL/CJUMP target from them).
Needs: Ghidra 12.2+ ($GHIDRA_INSTALL_DIR), PyGhidra installed from that Ghidra's Ghidra/Features/PyGhidra/pypkg/dist, the
packages in requirements-dev.txt, and for the DSP the ghidra-sharc extension with the VISA parcel-order patch
(tools/ghidra-scripts/ghidra-sharc-hxstomp.patch). Re-running replaces both projects (names given since are lost)."""
import argparse
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(REPO / 'tools'), str(REPO / 'tools' / 'sharc'), str(HERE)]
OUT = Path(os.environ.get('HX_GHIDRA_DIR', REPO / 'local' / 'ghidra')).resolve()
INSTALL = Path(os.environ.get('GHIDRA_INSTALL_DIR', 'C:/Tools/ghidra_12.2_PUBLIC'))
M4_NAME, DSP_NAME = 'hxstomp_m4_3.80.0.elf', 'hxstomp_dsp_3.80.0.ldr'


def headless(project_dir, name, binary, *extra):
    """analyzeHeadless: import BINARY into a new project and auto-analyze it."""
    if project_dir.exists():
        shutil.rmtree(project_dir)
    project_dir.mkdir(parents=True)
    script = INSTALL / 'support' / ('analyzeHeadless.bat' if os.name == 'nt' else 'analyzeHeadless')
    env = dict(os.environ, MAXMEM=os.environ.get('MAXMEM', '8G'))
    env.pop('PYTHONPATH', None)
    log = project_dir.parent / f'{name}_import.log'
    with open(log, 'w', encoding='utf-8', errors='replace') as f:
        r = subprocess.run([str(script), str(project_dir), name, '-import', str(binary), *extra,
                            '-analysisTimeoutPerFile', '3600'], stdout=f, stderr=subprocess.STDOUT, env=env,
                           stdin=subprocess.DEVNULL)
    text = log.read_text(encoding='utf-8', errors='replace')
    if r.returncode or 'Import succeeded' not in text:
        sys.exit(f'analyzeHeadless failed for {binary.name}: see {log}')
    print(f'  imported and analyzed {binary.name}')


# --- M4: LPC43xx peripherals from an SVD -------------------------------------------------------------------------------

CORTEX = [('SCS', 0xe000e000, 0x1000, {
    'SYST_CSR': 0x010, 'SYST_RVR': 0x014, 'SYST_CVR': 0x018, 'SYST_CALIB': 0x01c,
    **{f'NVIC_ISER{k}': 0x100 + 4 * k for k in range(8)}, **{f'NVIC_ICER{k}': 0x180 + 4 * k for k in range(8)},
    **{f'NVIC_ISPR{k}': 0x200 + 4 * k for k in range(8)}, **{f'NVIC_ICPR{k}': 0x280 + 4 * k for k in range(8)},
    **{f'NVIC_IABR{k}': 0x300 + 4 * k for k in range(8)}, **{f'NVIC_IPR{k}': 0x400 + 4 * k for k in range(60)},
    'SCB_CPUID': 0xd00, 'SCB_ICSR': 0xd04, 'SCB_VTOR': 0xd08, 'SCB_AIRCR': 0xd0c, 'SCB_SCR': 0xd10, 'SCB_CCR': 0xd14,
    'SCB_SHPR1': 0xd18, 'SCB_SHPR2': 0xd1c, 'SCB_SHPR3': 0xd20, 'SCB_SHCSR': 0xd24, 'SCB_CFSR': 0xd28, 'SCB_HFSR': 0xd2c,
    'SCB_MMFAR': 0xd34, 'SCB_BFAR': 0xd38, 'SCB_CPACR': 0xd88, 'NVIC_STIR': 0xf00, 'FPU_FPCCR': 0xf34,
    'FPU_FPCAR': 0xf38}), ('DWT', 0xe0001000, 0x1000, {'DWT_CTRL': 0x000, 'DWT_CYCCNT': 0x004})]


def _num(t):
    t = t.strip().lower()
    return int(t, 16) if t.startswith('0x') else int(t)


def svd_peripherals(svd):
    """[(name, base, size, {register: offset})] from a CMSIS SVD; derivedFrom and dim arrays resolved."""
    root = ET.parse(svd).getroot()
    per = {p.findtext('name'): p for p in root.iter('peripheral')}
    out = []
    for name, p in per.items():
        src = per.get(p.get('derivedFrom'), p)
        size = max([_num(ab.findtext('offset')) + _num(ab.findtext('size')) for ab in src.iter('addressBlock')] + [4])
        regs = {}
        for r in src.iter('register'):
            off, rname, dim = _num(r.findtext('addressOffset')), r.findtext('name'), r.findtext('dim')
            if dim:
                ix = r.findtext('dimIndex') or ''
                idx = ix.split(',') if ',' in ix else [str(k) for k in range(_num(dim))]
                for k, i in enumerate(idx):
                    regs[rname.replace('[%s]', i).replace('%s', i)] = off + k * _num(r.findtext('dimIncrement'))
            else:
                regs[rname] = off
        out.append((name, _num(p.findtext('baseAddress')), size, regs))
    return sorted(out, key=lambda x: x[1])


def apply_svd(prog, svd):
    from ghidra.program.model.data import UnsignedIntegerDataType
    from ghidra.program.model.symbol import SourceType
    import pyghidra
    mem, st, L = prog.getMemory(), prog.getSymbolTable(), prog.getListing()
    space = prog.getAddressFactory().getDefaultAddressSpace()
    n_blocks = n_labels = 0
    with pyghidra.transaction(prog, 'peripherals'):
        for name, base, size, regs in (svd_peripherals(svd) if svd else []) + CORTEX:
            start = space.getAddress(base)
            if not mem.intersects(start, start.add(size - 1)):
                b = mem.createUninitializedBlock(name, start, size, False)
                b.setRead(True); b.setWrite(True); b.setVolatile(True)
                n_blocks += 1
            for rname, off in regs.items():
                a = space.getAddress(base + off)
                if mem.getBlock(a) is None:
                    continue
                st.createLabel(a, f'{name}_{rname}', SourceType.IMPORTED)
                n_labels += 1
                if L.getDefinedDataAt(a) is None and L.getInstructionAt(a) is None:
                    with contextlib.suppress(Exception):
                        L.createData(a, UnsignedIntegerDataType.dataType)
    print(f'  {n_blocks} peripheral blocks, {n_labels} register labels')


# --- DSP: DDR2 code and the function entries -----------------------------------------------------------------------------

def dsp_roots():
    """[short-word address] of every function entry hotcold.py's walk finds (48-bit ISA at its short-word alias)."""
    with contextlib.redirect_stdout(io.StringIO()):
        import hotcold as hc
    reached = hc.hot3 | hc.main3 | hc.cold3 | hc.tab_all
    call = re.compile(r'\b(CALL|CJUMP)\s+(?:\(PC,\s*)?(0x[0-9a-fA-F]+|\d+)')
    fn = set(hc.procs) | {x for r in hc.rows for k, x in enumerate(r) if k in (1, 2, 3, 4, 6) and x > 0x80000}
    fn |= set(hc.IRQS) | {hc.RESET} | {v for a, v in hc.img.dm.items() if hc.is_code(v)}
    for a in reached:
        r = hc.insn(a)
        m = r and call.search(r[0])
        if m:
            fn.add(int(m.group(2), 0))
    return sorted(3 * a - (a & 0xe0000) if a < 0x100000 else a
                  for a in fn if a and (a in hc.img.pm or a in hc.img.sw))


def seed_dsp(prog, roots):
    import jpype
    import pyghidra
    from java.io import ByteArrayInputStream
    from ghidra.app.cmd.disassemble import DisassembleCommand
    from ghidra.app.cmd.function import CreateFunctionCmd
    from ghidra.program.model.address import AddressSet
    from ghidra.util.task import ConsoleTaskMonitor
    mon, mem = ConsoleTaskMonitor(), prog.getMemory()
    sw = prog.getAddressFactory().getAddressSpace('sw')       # 16-bit units: getAddress takes a BYTE offset (x2)
    with pyghidra.transaction(prog, 'DDR2 code'):
        src = mem.getBlock('ext_300000')
        n = int(src.getSize())
        buf = jpype.JArray(jpype.JByte)(n)
        src.getBytes(src.getStart(), buf)
        raw = bytes(b & 0xff for b in buf)
        out = bytearray()
        for k in range(0, n - 3, 4):                         # dm word 0x300000 + k, big-endian in Ghidra: high, low
            out += raw[k + 2:k + 4] + raw[k:k + 2]           # parcel 0x600000 + 2k is the low half, + 2k + 1 the high
        b = mem.createInitializedBlock('ddr2_sw', sw.getAddress(0x600000 * 2), ByteArrayInputStream(bytes(out)),
                                       len(out), mon, False)
        b.setRead(True); b.setExecute(True)
    made = 0
    with pyghidra.transaction(prog, 'functions'):
        for a in roots:
            addr = sw.getAddress(a * 2)
            if mem.getBlock(addr) is None:
                continue
            DisassembleCommand(AddressSet(addr), None, True).applyTo(prog, mon)
            if prog.getFunctionManager().getFunctionAt(addr) is None and CreateFunctionCmd(addr).applyTo(prog, mon):
                made += 1
    pyghidra.analyze(prog, mon)
    print(f'  DDR2 code mapped ({len(out) // 2} parcels); {made} functions made from {len(roots)} entries; '
          f'{prog.getFunctionManager().getFunctionCount()} functions, {prog.getListing().getNumInstructions()} instructions')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('hxf')
    ap.add_argument('--svd', help='NXP LPC43xx SVD file for the peripheral names')
    ap.add_argument('--only', choices=('m4', 'dsp'))
    args = ap.parse_args()
    os.environ['HX_STOMP_HXF'] = str(Path(args.hxf).resolve())
    os.environ['HX_REPO'] = str(REPO)
    OUT.mkdir(parents=True, exist_ok=True)
    import pyghidra
    from ghidra_util import open_program  # noqa: F401  (checks the helper imports before the long steps)
    if args.only != 'dsp':
        import m4_elf
        import hxf_ram
        segs, entry = hxf_ram.app_segments(hxf_ram.load(args.hxf)[0])
        elf = OUT / M4_NAME
        print(f'M4: {elf} ({m4_elf.write_elf(str(elf), segs, entry, m4_elf.symbols(segs))} symbols)')
        headless(OUT / 'proj', 'hxstomp', elf, '-processor', 'ARM:LE:32:Cortex')
        pyghidra.start(install_dir=INSTALL)
        with open_program(OUT / 'proj', 'hxstomp', '/' + M4_NAME, save='peripherals') as prog:
            apply_svd(prog, args.svd)
    if args.only != 'm4':
        import patch_amp
        import l6ia
        l6, _ = patch_amp.load_l6ia_from_any(args.hxf)
        e = l6ia.parse(l6)[2]
        ldr = OUT / DSP_NAME
        ldr.write_bytes(l6[e['payload_off']:e['payload_off'] + e['payload_len']])
        print(f'DSP: {ldr}')
        roots = dsp_roots()
        headless(OUT / 'proj_dsp', 'hxstomp_dsp', ldr)
        pyghidra.start(install_dir=INSTALL)
        import dsp_names
        table = dsp_names.names(args.hxf, log=print)
        with open_program(OUT / 'proj_dsp', 'hxstomp_dsp', '/' + DSP_NAME, save='seeded') as prog:
            seed_dsp(prog, sorted(set(roots) | set(table)))
            dsp_names.apply(prog, table)
    print(f'done: open {OUT / "proj"} or {OUT / "proj_dsp"} in Ghidra, or use tools/ghidra-scripts/decomp.py')


if __name__ == '__main__':
    main()
