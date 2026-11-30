"""ghidra_util.py: open a program of the HX Stomp's Ghidra projects from PyGhidra (pyghidra.start() first)."""
import contextlib
import shutil
import sys
import tempfile
from pathlib import Path


@contextlib.contextmanager
def open_program(folder, name, program, save=None, writable=False):
    """The program PROGRAM of the project NAME in FOLDER. While the project is open elsewhere (the Ghidra GUI, or a
    ghidra MCP server, which keeps it open for the whole Claude Code session) a snapshot copy is read instead, unless
    WRITABLE. SAVE: a change description to save the program under on leaving."""
    import pyghidra
    folder = Path(folder)
    snap = None
    try:
        project = pyghidra.open_project(str(folder.resolve()), name)
    except Exception as e:                 # LockException: the GUI or a ghidra MCP server has it (a lock file alone
        if 'lock' not in str(e).lower():   # can be stale, so only Ghidra's refusal counts)
            raise
        if writable or save:
            sys.exit(f'{folder} is open elsewhere (the Ghidra GUI or a ghidra MCP server): close it there first')
        snap = Path(tempfile.mkdtemp(prefix='hxghidra_'))
        shutil.copytree(folder, snap / folder.name, ignore=shutil.ignore_patterns('*.lock', '*.lock~'))
        print(f'// {folder.name} is open elsewhere: reading a snapshot of it', file=sys.stderr)
        project = pyghidra.open_project(str((snap / folder.name).resolve()), name)
    try:
        with pyghidra.program_context(project, program) as prog:
            yield prog
            if save:
                from ghidra.util.task import ConsoleTaskMonitor
                prog.save(save, ConsoleTaskMonitor())
    finally:
        project.close()
        if snap:
            shutil.rmtree(snap, ignore_errors=True)
