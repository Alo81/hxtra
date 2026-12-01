"""snapemu - run the HX Stomp's own M4 code (stock and HXtra's, as the unit held it) in unicorn from a memory snapshot of the unit
(tools/hx_memread.py snapshot DIR, a build with HX_MEM_READ=1).

A snapshot holds Line 6's code and data: it lives outside the repository (HX_SNAPSHOTS, default F:/repos/hxtra-work/snapshots, or
../snapshots beside the checkout) and a test that needs one skips without it. Every region of the snapshot is mapped as it was
read; the peripherals (0x40000000.., the M4's own 0xe0000000..) are mapped too, reading 0 and logging each access, so a run
that touches the hardware shows where. Functions that block or need another task (the RTOS's locks, waits, wake-ups) are stubbed
by address. Unlike tests/m4emu.py, any code in the snapshot may run: the point is the stock code around HXtra's hooks."""
import collections
import json
import os
import struct

import pytest

unicorn = pytest.importorskip('unicorn', reason='no unicorn (pip install unicorn)')
from unicorn import arm_const as A  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERIPHERALS = ((0x40000000, 0x00300000), (0xe0000000, 0x00100000))   # the LPC43xx's, then the M4's own (NVIC, SysTick, SCB)
STACK_TOP = 0x2fff0000              # a stack of our own, outside the snapshot's SDRAM
STACK_SIZE = 0x10000
RETURN = 0x2fff8000                 # where a called function returns to; emulation stops there
STEPS = 5_000_000
BX_LR = struct.pack('<H', 0x4770)

# The RTOS and GUI library calls the UI task's paths make (PLT stubs into the 0x10000000 segment): each takes or gives a lock
# or wakes a task, which an emulated run has no other task for. By default they return 0.
LOCKS = {
    0x28e24a90: 'lock (request word)',
    0x28e249a8: 'unlock (request word)',
    0x28e24970: 'widget lock',
    0x28e24ae8: 'widget unlock',
    0x28e24c00: 'stream lock',
    0x28e24bb0: 'stream unlock',
    0x28e24ac0: 'wake a task (event flags)',
}
# The eMMC's read and write (the card's sectors: images load from Entry 8 on first use). A RAM run hooks both at 0x29000000,
# above what a 16 MB snapshot holds; the emulator has no card. Stubbed to return 0 (done), the buffer left as it was.
# A stream's write (stream, bytes, n): it waits for room in the stream's queue, which no task empties here (the DSP link's
# messages: um_changed's send of a level reaches it). Stubbed: the bytes kept in Snap.sent, n returned.
STREAM_WRITE = 0x28dabd9c
EMMC = {0x28da5354: 'eMMC read', 0x28da5708: 'eMMC write'}


SNAPSHOTS = (os.environ.get('HX_SNAPSHOTS'), 'F:/repos/hxtra-work/snapshots', os.path.join(ROOT, '..', 'snapshots'))


def snapshot_dir(name):
    """The snapshot DIR/name, or skip the test."""
    for base in SNAPSHOTS:
        if base and os.path.exists(os.path.join(base, name, 'snapshot.json')):
            return os.path.join(base, name)
    pytest.skip(f'no snapshot {name} (tools/hx_memread.py snapshot; HX_SNAPSHOTS names their folder)')


class Snap:
    """A unicorn M4 holding a snapshot: regions, peripherals that log, stubs by address, calls."""

    def __init__(self, path, locks=LOCKS | EMMC):
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
        with open(os.path.join(path, 'snapshot.json')) as f:
            self.meta = json.load(f)
        import faulthandler
        loud = faulthandler.is_enabled()
        faulthandler.disable()      # unicorn's first write to a new map takes an access fault it handles; on Windows faulthandler prints it
        try:
            for r in self.meta['regions']:
                self.uc.mem_map(r['base'], r['size'])
                with open(os.path.join(path, r['file']), 'rb') as f:
                    self.uc.mem_write(r['base'], f.read())
        finally:
            if loud:
                faulthandler.enable()
        self.uc.mem_map(STACK_TOP - STACK_SIZE, 2 * STACK_SIZE)
        self.io = []                # (pc, 'r'/'w', address, size, value) of every peripheral access
        self.log = []               # (stub address, r0..r3) of every stub call
        self.stubs = {}
        self.calls_into = {}        # with trace_calls: each call target in the 0x10000000 segment, and how often
        for base, size in PERIPHERALS:
            self.uc.mem_map(base, size)
            self.uc.hook_add(unicorn.UC_HOOK_MEM_READ | unicorn.UC_HOOK_MEM_WRITE, self._io, begin=base, end=base + size - 1)
        self.uc.hook_add(unicorn.UC_HOOK_INTR, self._intr)
        self.trail = collections.deque(maxlen=48)      # the last blocks run: where a run went wrong
        self.uc.hook_add(unicorn.UC_HOOK_BLOCK, lambda uc, addr, size, data: self.trail.append(addr))
        self.intr = []
        for fn, what in locks.items():
            self.stub(fn, lambda m: m.reg('r0', 0))
        self.sent = []              # (stream, bytes) of each stream write (STREAM_WRITE): the messages to the DSP
        self.stub(STREAM_WRITE, self._send)

    def _send(self, m):
        self.sent.append((m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))))
        m.reg('r0', m.reg('r2'))

    def _io(self, uc, access, addr, size, value, data):
        pc = self.reg('pc')
        self.io.append((pc, 'w' if access == unicorn.UC_MEM_WRITE else 'r', addr, size, value))

    def _intr(self, uc, intno, data):
        self.intr.append((self.reg('pc'), intno))
        uc.emu_stop()

    def stub(self, fn, handler=None, code=BX_LR):
        """At fn (bit 0 ignored): log the call, handler(snap), then run code (by default bx lr). Stubbing fn again replaces it."""
        fn &= ~1
        self.uc.mem_write(fn, bytes(code))
        known = fn in self.stubs
        self.stubs[fn] = handler
        if known:
            return

        def hit(uc, addr, size, data):
            self.log.append((fn, tuple(self.reg(f'r{i}') for i in range(4))))
            if self.stubs[fn]:
                self.stubs[fn](self)
        self.uc.hook_add(unicorn.UC_HOOK_CODE, hit, begin=fn, end=fn)

    def trace_calls(self, lo=0x10000000, hi=0x10100000):
        """Count each block entered in [lo, hi): which library functions a run reaches."""
        def blk(uc, addr, size, data):
            self.calls_into[addr] = self.calls_into.get(addr, 0) + 1
        self.uc.hook_add(unicorn.UC_HOOK_BLOCK, blk, begin=lo, end=hi - 1)

    def calls(self, fn):
        return [regs for at, regs in self.log if at == fn & ~1]

    def reg(self, n, value=None):
        r = getattr(A, f'UC_ARM_REG_{n.upper()}')
        if value is None:
            return self.uc.reg_read(r)
        self.uc.reg_write(r, value & 0xffffffff)

    def u8(self, va, value=None):
        if value is None:
            return self.uc.mem_read(va, 1)[0]
        self.uc.mem_write(va, bytes([value & 0xff]))

    def u16(self, va):
        return struct.unpack('<H', self.uc.mem_read(va, 2))[0]

    def u32(self, va, value=None):
        if value is None:
            return struct.unpack('<I', self.uc.mem_read(va, 4))[0]
        self.uc.mem_write(va, struct.pack('<I', value & 0xffffffff))

    def read(self, va, n):
        return bytes(self.uc.mem_read(va, n))

    def write(self, va, data):
        self.uc.mem_write(va, bytes(data))

    def scratch(self, data, at=STACK_TOP + 0x100):
        """data placed in memory of our own (above the stack) -> its address."""
        self.write(at, data)
        return at

    def backtrace(self):
        """The words on the stack that look like Thumb return addresses into the app's code, innermost first."""
        sp = self.reg('sp')
        words = struct.unpack(f'<{(STACK_TOP - sp) // 4}I', self.read(sp, STACK_TOP - sp)) if sp < STACK_TOP else ()
        return ' '.join(f'{w - 1:#x}' for w in words if w & 1 and 0x28d8fa80 <= w < 0x28f00000)

    def call(self, fn, *args, steps=STEPS):
        """fn(args) (r0-r3) -> r0, on a stack of our own; fails on a stray interrupt (svc) or a run that does not return."""
        for i, a in enumerate(args):
            self.reg(f'r{i}', a)
        self.reg('sp', STACK_TOP)
        self.reg('lr', RETURN | 1)
        self.uc.mem_write(RETURN, BX_LR)
        self.intr.clear()
        try:
            self.uc.emu_start(fn | 1, RETURN, count=steps)
        except unicorn.UcError as e:
            raise AssertionError(f'{e} at pc {self.reg("pc"):#x}, lr {self.reg("lr"):#x}; the last blocks: '
                                 + ' '.join(f'{a:#x}' for a in self.trail)) from None
        assert not self.intr, f'an exception (svc?) at {self.intr[0][0]:#x}'
        assert self.reg('pc') == RETURN, f'still running at {self.reg("pc"):#x} after {steps} instructions; '             f'return addresses on the stack: {self.backtrace()}'
        return self.reg('r0')


def cache_dir():
    """Where images are unpacked: HX_SNAP_CACHE, else .cache in the snapshots' folder (Line 6's code and data, like them)."""
    if os.environ.get('HX_SNAP_CACHE'):
        return os.environ['HX_SNAP_CACHE']
    base = next((b for b in SNAPSHOTS if b and os.path.isdir(b)), None)
    if base is None:
        pytest.skip('no snapshots folder to unpack images in (HX_SNAPSHOTS, HX_SNAP_CACHE)')
    return os.path.join(base, '.cache')


_EXTRACT = r"""
import os, struct, sys
sys.path.insert(0, sys.argv[1])
import hxf_ram, patch_amp as pa
hxf, out = sys.argv[2], sys.argv[3]
for i, e in enumerate(hxf_ram.load(hxf)):
    open(os.path.join(out, 'entry%d.bin' % i), 'wb').write(e)
e0 = pa.get_entry_swapped(pa.load_l6ia_from_any(hxf)[0], 0)
_, off, size, va, _ = pa._parse_e0_segments(e0)[-1]
open(os.path.join(out, 'code.bin'), 'wb').write(struct.pack('<I', va) + bytes(e0[off:off + size]))
open(os.path.join(out, 'done'), 'w').write('')
"""


def extracted(hxf):
    """The folder of hxf's entries (entryN.bin, in the eMMC's form) and Entry 0's code segment (code.bin: u32 address, bytes),
    unpacked once per image (by its md5) into cache_dir(). The unpacking runs in a child process: decompressing an image costs ~1 GB
    of memory that a process does not give back, which every pytest worker would otherwise hold."""
    import hashlib
    import subprocess
    import sys
    md5 = hashlib.md5(open(hxf, 'rb').read()).hexdigest()
    out = os.path.join(cache_dir(), md5)
    if not os.path.exists(os.path.join(out, 'done')):
        os.makedirs(out, exist_ok=True)
        subprocess.run([sys.executable, '-c', _EXTRACT, os.path.join(ROOT, 'tools'), hxf, out], check=True,
                       env={k: v for k, v in os.environ.items() if k != 'PYTHONPATH'})
    return out


def entry0_code(hxf):
    """(address, bytes) of the code segment (the last, 0x28d8fa80..) of an .hxf's Entry 0."""
    data = open(os.path.join(extracted(hxf), 'code.bin'), 'rb').read()
    return struct.unpack_from('<I', data)[0], data[4:]


def overlay(snap, ran_hxf, new_hxf):
    """Another build's code on the snapshot: each byte of the code segment that the run had not changed (the snapshot holds what
    ran_hxf, the build it was taken from, loaded) becomes new_hxf's; bytes the run changed (data kept in the segment, a RAM run's
    hooks) stay as the snapshot has them. -> how many bytes changed. Sound while the two builds keep their data where it was:
    HXtra's module variables move with the modules, and come back as new_hxf loads them."""
    va, old = entry0_code(ran_hxf)
    va2, new = entry0_code(new_hxf)
    assert va == va2
    live = snap.read(va, max(len(old), len(new)))
    out = bytearray(live)
    for i in range(len(new)):
        if i >= len(old) or live[i] == old[i]:
            out[i] = new[i]
    snap.write(va, out)
    return sum(a != b for a, b in zip(out, live))


def card(snap, hxf):
    """The eMMC's reads served from hxf's entries (as tools/hxf_ram.py puts them on the card): read(buf, sector, count) ->
    count * 512. Sectors outside every entry's partition read as zeros. snap.card_reads logs (sector, count)."""
    import hxf_ram
    folder = extracted(hxf)
    snap.card_reads = []

    def sector_of(s):
        i = next((i for i in range(len(hxf_ram.PAYLOAD)) if hxf_ram.PAYLOAD[i] <= s and
                  (hxf_ram.PART_END[i] is None or s < hxf_ram.PART_END[i])), None)
        if i is None:
            return b''
        with open(os.path.join(folder, 'entry%d.bin' % i), 'rb') as f:
            f.seek((s - hxf_ram.PAYLOAD[i]) * hxf_ram.SECTOR)
            return f.read(hxf_ram.SECTOR)

    def read(m):
        buf, sector, count = m.reg('r0'), m.reg('r1'), m.reg('r2')
        snap.card_reads.append((sector, count))
        m.write(buf, b''.join(sector_of(s).ljust(hxf_ram.SECTOR, b'\0') for s in range(sector, sector + count)))
        m.reg('r0', count * hxf_ram.SECTOR)
    snap.stub(0x28da5354, read)


FB0, FB_BYTES = 0x28d1ce98, 0x25800
VIEW_LISTS = (0x281f35b8, 0x281f3d2c)       # list A (the bottom half's views), list B (the top view's): docs/research/m4/home-screen.md


def screen(snap, fb=FB0, clear=False, steps=50_000_000):
    """The screen as the UI loop paints it: into fb (as the snapshot or the last paint left it, as the unit's buffers hold the
    frame before: a paint draws only what changed), the first active view of list A, then of list B, each paint(fb, view)
    -> RGB rows (240 x 320 x 3, numpy)."""
    import numpy as np
    if clear:
        snap.write(fb, bytes(FB_BYTES))
    for head in VIEW_LISTS:
        node = snap.u32(head)
        while node:
            if snap.u32(node) & 1:
                if snap.u32(node + 4):
                    snap.call(snap.u32(node + 4), fb, snap.u32(node + 0xc), steps=steps)
                break
            node = snap.u32(node + 0x14)
    f = np.frombuffer(snap.read(fb, FB_BYTES), '<u2').reshape(320, 240).T[::-1]     # column-major, bottom-up
    return np.stack([(f & 31) * 255 // 31, (f >> 5 & 63) * 255 // 63, (f >> 11 & 31) * 255 // 31], -1).astype(np.uint8)  # blue high
