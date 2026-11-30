"""decomp.py: Ghidra's view of HX Stomp code from the projects tools/ghidra-scripts/setup_projects.py builds (docs/tooling.md).

    decomp.py [--dsp] ADDR [ADDR ...]       each function containing ADDR, decompiled to C
    decomp.py [--dsp] --callers ADDR        what calls or references ADDR, and the function each reference is in
    decomp.py [--dsp] --name ADDR NAME      rename the function at ADDR (saved in the project)

M4 addresses as in the firmware (0x28d98730; Thumb bit ignored). --dsp: the SHARC project, addresses as visa_dis.py prints them
(48-bit ISA 0x8c100.., VISA short-word 0x13ac4a.., DDR2 VISA 0x600000..). While the project is open in the GUI or a
ghidra MCP server, reading works from a snapshot; --name needs it closed. $HX_GHIDRA_DIR, $GHIDRA_INSTALL_DIR as setup_projects.py."""
import os
import sys
from pathlib import Path

import pyghidra

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ghidra_util import open_program  # noqa: E402

OUT = Path(os.environ.get('HX_GHIDRA_DIR', HERE.parent.parent / 'local' / 'ghidra'))
INSTALL = Path(os.environ.get('GHIDRA_INSTALL_DIR', 'C:/Tools/ghidra_12.2_PUBLIC'))


def main(argv):
    dsp = bool(argv) and argv[0] == '--dsp'
    argv = argv[1:] if dsp else argv
    if not argv:
        sys.exit(__doc__)
    pyghidra.start(install_dir=INSTALL)
    from ghidra.app.decompiler import DecompileOptions, DecompInterface
    from ghidra.program.model.symbol import SourceType
    from ghidra.util.task import ConsoleTaskMonitor
    where = (OUT / 'proj_dsp', 'hxstomp_dsp', '/hxstomp_dsp_3.80.0.ldr') if dsp else \
        (OUT / 'proj', 'hxstomp', '/hxstomp_m4_3.80.0.elf')
    rename = argv[0] == '--name'
    with open_program(*where, save='rename' if rename else None) as prog:
        fm = prog.getFunctionManager()
        if dsp:
            sw = prog.getAddressFactory().getAddressSpace('sw')

            def addr(s):
                a = int(s, 16)
                a = 3 * a - (a & 0xe0000) if a < 0x100000 else a      # a 48-bit address: its short-word alias
                return sw.getAddress(a * 2)                           # Ghidra's offset counts bytes
        else:
            def addr(s):
                return prog.getAddressFactory().getDefaultAddressSpace().getAddress(int(s, 16) & ~1)
        if argv[0] == '--callers':
            for ref in prog.getReferenceManager().getReferencesTo(addr(argv[1])):
                f = fm.getFunctionContaining(ref.getFromAddress())
                print(f'{ref.getFromAddress()}  {ref.getReferenceType()}  in '
                      f'{f.getName() + " @ " + str(f.getEntryPoint()) if f else "?"}')
            return
        if rename:
            import pyghidra as pg
            f = fm.getFunctionContaining(addr(argv[1]))
            with pg.transaction(prog, 'rename'):
                f.setName(argv[2], SourceType.USER_DEFINED)
            print(f'{f.getEntryPoint()} -> {argv[2]}')
            return
        opts = DecompileOptions()
        opts.grabFromProgram(prog)            # without it, literal-pool constants are not folded into names
        dec = DecompInterface()
        dec.setOptions(opts)
        dec.openProgram(prog)
        for s in argv:
            f = fm.getFunctionContaining(addr(s))
            if f is None:
                print(f'// {s}: in no function')
                continue
            r = dec.decompileFunction(f, 120, ConsoleTaskMonitor())
            print(f'// {f.getName()} @ {f.getEntryPoint()}')
            print(r.getDecompiledFunction().getC() if r.decompileCompleted() else f'// failed: {r.getErrorMessage()}')


if __name__ == '__main__':
    main(sys.argv[1:])
