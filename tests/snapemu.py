"""snapemu - run the HX Stomp's own M4 code (stock and HXtra's) in unicorn from a memory snapshot of the unit, with today's HXtra
code on it (docs/research/m4/snapshot-emulator.md).

    s = snapemu.load('home_preset78')         # the snapshot, this checkout's build overlaid, the card served from it
    s.call(s.sym('usb_monitor.s:ml_apply'), ...)   # any function, stock or HXtra's, on a stack of our own -> r0
    rgb = snapemu.screen(s)                   # the screen as the UI loop paints it
    snapemu.midi_in(s, 0, 38, 64)             # a CC on MIDI channel 1 through the receiver, then the key queue drained and posted

The `snapshot` fixture (tests/conftest.py) is load. A snapshot (tools/unit/capture.py, a RAM run of a build with HX_MEM_READ=1)
holds Line 6's code and data: it lives outside the repository (HX_SNAPSHOTS, default F:/repos/hxtra-work/snapshots, or
../snapshots beside the checkout) and a test that needs one skips without it.

load(name, code=...) puts code on the snapshot:
  'current' (default)  this checkout's build with the snapshot's flags (tools/snapshot_image.py: built once a key of the sources)
  'ran'                the code as the unit ran it (a bug test that reproduces the image the bug was seen on)
  PATH.hxf             another image (its symbols from PATH.symbols.json when there is one)
merge() overlays it: each byte of Entry 0's loaded segments that the run had not changed becomes the new build's, each byte the
run changed (state) stays; HXtra's code cave is the new build's, and the state of each of its modules is carried over symbol span by
symbol span (a span the new build has at the same length keeps the run's bytes), and words anywhere in the snapshot that pointed
into a carried span are moved with it. s.merged says what was carried, lost and moved.

Every region of the snapshot is mapped as it was read; the peripherals (0x40000000.., the M4's own 0xe0000000..) are mapped too,
reading 0 and logging each access, so a run that touches the hardware shows where. Functions that block or need another task (the
RTOS's locks, waits, wake-ups, the stream to the DSP, the eMMC) are stubbed by address. Unlike tests/m4emu.py, any code in the
snapshot may run: the point is the stock code around HXtra's hooks."""
import collections
import functools
import json
import os
import struct
import sys

import pytest

unicorn = pytest.importorskip('unicorn', reason='no unicorn (pip install unicorn)')
from unicorn import arm_const as A  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import snapshot_image  # noqa: E402

PERIPHERALS = ((0x40000000, 0x00300000), (0xe0000000, 0x00100000))   # the LPC43xx's, then the M4's own (NVIC, SysTick, SCB)
STACK_TOP = 0x2fff0000              # a stack of our own, outside the snapshot's SDRAM (32 MB: 0x28000000..0x2a000000)
STACK_SIZE = 0x10000
RETURN = 0x2fff8000                 # where a called function returns to; emulation stops there
STEPS = 5_000_000
BX_LR = struct.pack('<H', 0x4770)
CODE_LO, CODE_HI = 0x28d8fa80, 0x28f00000     # Entry 0's code segment, HXtra's cave after it: return addresses for backtrace()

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
# The eMMC's read and write. A RAM run hooks both (its overlay at 0x29000000); the emulator has no card: card() serves the reads
# from an image's entries, writes return 0 (done) and change nothing.
EMMC = {0x28da5354: 'eMMC read', 0x28da5708: 'eMMC write'}
EMMC_READ = 0x28da5354
# A stream's write (stream, bytes, n): it waits for room in the stream's queue, which no task empties here (the DSP link's
# messages: um_changed's send of a level reaches it). Stubbed: the bytes kept in Snap.sent, n returned.
STREAM_WRITE = 0x28dabd9c
# The frame clear (): it fills the next frame buffer by DMA channel 7 (0x28da140c, the chain of descriptors at FB_CLEAR_LLI + 800 x
# the buffer index FB_NEXT, each word from FB_FILL) under a lock and waits for the DMA's done interrupt, which never comes here (a
# view change in the UI task's requests reaches it: an svc at 0x100008f8). Stubbed: the chain run as the DMA would.
FB_CLEAR, FB_CLEAR_LLI, FB_NEXT, FB_FILL = 0x28db8554, 0x281f28cc, 0x281f322c, 0x281cf818

SNAPSHOTS = snapshot_image.SNAPSHOTS


def snapshot_dir(name):
    """The snapshot DIR/name, or skip the test."""
    for base in SNAPSHOTS:
        if base and os.path.exists(os.path.join(base, name, 'snapshot.json')):
            return os.path.join(base, name)
    pytest.skip(f'no snapshot {name} (tools/unit/capture.py; HX_SNAPSHOTS names their folder)')


class Snap:
    """A unicorn M4 holding a snapshot: regions, peripherals that log, stubs by address, calls."""

    def __init__(self, path, locks=LOCKS | EMMC):
        self.path = path
        self.uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB | unicorn.UC_MODE_MCLASS)
        with open(os.path.join(path, 'snapshot.json')) as f:
            self.meta = json.load(f)
        self.regions = [(r['base'], r['size']) for r in self.meta['regions']]
        import faulthandler
        loud = faulthandler.is_enabled()
        faulthandler.disable()      # unicorn's first write to a new map takes an access fault it handles; on Windows faulthandler prints it
        try:
            for r in self.meta['regions']:
                self.uc.mem_map(r['base'], r['size'])
                with open(os.path.join(path, r['file']), 'rb') as f:
                    self.uc.mem_write(r['base'], f.read())
            self.uc.mem_map(STACK_TOP - STACK_SIZE, 2 * STACK_SIZE)
        finally:
            if loud:
                faulthandler.enable()
        self.io = []                # (pc, 'r'/'w', address, size, value) of every peripheral access
        self.log = []               # (stub address, r0..r3) of every stub call
        self.stubs = {}
        self.calls_into = {}        # with trace_calls: each call target in the 0x10000000 segment, and how often
        self.placement = None       # the code's placement record (tools/patch_menu.py placement): its modules and symbols
        self.merged = None          # merge()'s report
        self.code = 'ran'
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
        self.stub(FB_CLEAR, self._clear)

    def _send(self, m):
        self.sent.append((m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))))
        m.reg('r0', m.reg('r2'))

    def _clear(self, m):
        m.u32(FB_FILL, 0)
        d = FB_CLEAR_LLI + 800 * m.u32(FB_NEXT)
        for _ in range(64):
            src, dst, lli, ctl = (m.u32(d + 4 * i) for i in range(4))
            m.write(dst, m.read(src, 4) * (ctl & 0xfff))        # 32-bit words, the source fixed, the destination stepping
            if not lli:
                return
            d = lli
        raise AssertionError('the frame clear DMA chain does not end')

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

    def sym(self, name):
        """The address of an HXtra symbol of the code on the snapshot: 'name' (in whichever module has it, once) or 'file.s:name'."""
        if self.placement is None:
            raise KeyError(f'{name}: no symbols for this code (an .hxf without its .symbols.json)')
        table = self.placement['symbols']
        if ':' in name:
            mod, _, n = name.partition(':')
            return table[mod][n]
        hits = [t[name] for t in table.values() if name in t]
        if len(hits) != 1:
            raise KeyError(f'{name}: in {len(hits)} modules; name it as file.s:{name}')
        return hits[0]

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
        return ' '.join(f'{w - 1:#x}' for w in words if w & 1 and CODE_LO <= w < CODE_HI)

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
        assert self.reg('pc') == RETURN, f'still running at {self.reg("pc"):#x} after {steps} instructions; ' \
                                         f'return addresses on the stack: {self.backtrace()}'
        return self.reg('r0')


# ---------------------------------------------------------------------------------------------------------------- the code

def unavailable(fn, *args):
    """fn(args), or a skip when what it needs is not here (snapshot_image.Unavailable)."""
    try:
        return fn(*args)
    except snapshot_image.Unavailable as e:
        pytest.skip(str(e))


@functools.lru_cache(maxsize=None)
def _current(flags):
    return unavailable(snapshot_image.build, dict(flags))


def current_build(flags):
    """This checkout's build with flags ({VAR: value}): its folder (image.hxf, symbols.json), built once a key of the sources."""
    return _current(tuple(sorted(flags.items())))


def flags_of(meta):
    if 'flags' not in meta:
        pytest.skip('the snapshot names no build flags (snapshot.json "flags")')
    return meta['flags']


def ran(path, meta):
    """(Entry 0 as tools/patch_amp.py reads it, placement or None, .hxf or None) of the build the snapshot at path ran."""
    image = meta.get('image')
    image = image if image and os.path.exists(image) else None
    e0 = os.path.join(path, meta.get('entry0', 'entry0.bin'))
    if os.path.exists(e0):
        e0 = open(e0, 'rb').read()
    elif image:
        e0 = open(os.path.join(unavailable(snapshot_image.extracted, image), 'entry0_swapped.bin'), 'rb').read()
    else:
        pytest.skip(f'{path}: no entry0.bin, and its image {meta.get("image")} is not here')
    sym = os.path.join(path, meta.get('symbols', 'symbols.json'))
    return e0, (json.load(open(sym)) if os.path.exists(sym) else None), image


def load(name, code='current', card_from=None):
    """The snapshot name with code on it (module docstring) and the card served from code's image (or card_from, an .hxf):
    a Snap, or a skip."""
    path = snapshot_dir(name)
    s = Snap(path)
    old_e0, old_pl, old_hxf = ran(path, s.meta)
    if code == 'ran':
        s.placement, hxf = old_pl, old_hxf
        if hxf is None:     # the card from today's build: its images (Entries 7, 8) are stock but for HXtra's own
            hxf = os.path.join(current_build(flags_of(s.meta)), 'image.hxf')
    else:
        if code == 'current':
            folder = current_build(flags_of(s.meta))
            hxf, pl = os.path.join(folder, 'image.hxf'), os.path.join(folder, 'symbols.json')
        else:
            hxf, pl = code, os.path.splitext(code)[0] + '.symbols.json'
            if not os.path.exists(hxf):
                pytest.skip(f'no image {hxf}')
        new_pl = json.load(open(pl)) if os.path.exists(pl) else None
        new_e0 = open(os.path.join(unavailable(snapshot_image.extracted, hxf), 'entry0_swapped.bin'), 'rb').read()
        s.merged = merge(s, old_e0, new_e0, old_pl if new_pl else None, new_pl)
        s.placement = new_pl
    s.code = code
    card(s, card_from or hxf)
    return s


def spans(placement):
    """{(block key, symbol): (address, length)} of a placement record (tools/patch_menu.py placement): each block of the cave,
    a module's cut at each of its symbols (named by the first by name at an offset), any other block whole."""
    out = {}
    for va, size, key in placement.get('blocks', ()):
        m = placement['modules'].get(key)
        if m is None:
            out[(key, '')] = (va, size)
            continue
        at = {}
        for n, off in sorted(m['symbols'].items(), key=lambda kv: (kv[1], kv[0])):
            at.setdefault(off, n)
        offs = sorted(o for o in at if 0 <= o < m['size'])
        if not offs or offs[0] != 0:
            offs = [0] + offs
            at.setdefault(0, '')
        for i, o in enumerate(offs):
            out[(key, at[o])] = (va + o, (offs[i + 1] if i + 1 < len(offs) else m['size']) - o)
    return out


def merge(snap, old_e0, new_e0, old_pl=None, new_pl=None):
    """Overlay a build's Entry 0 (new_e0) on a snapshot taken running old_e0 (module docstring). With both placement records,
    HXtra's cave is the new build's and the state in each of its blocks is carried span by span (spans()); without, every byte is merged as a stock one
    (sound only when the two builds place their code alike). -> {'stock': bytes that became the new build's outside the cave,
    'carried': run-changed bytes carried into the new cave, 'lost': [(module, span, bytes)] of run-changed spans the new build
    has not at the same length, 'moved': pointer words moved, 'stray': words left pointing into the old cave outside every
    carried span}."""
    import numpy as np
    olds, news = snapshot_image.segments(old_e0), snapshot_image.segments(new_e0)
    assert [va for va, _ in olds] == [va for va, _ in news], 'the two builds load Entry 0 to different places'
    report = {'stock': 0, 'carried': 0, 'lost': [], 'moved': 0, 'stray': 0}
    caves = []
    if old_pl and new_pl:
        caves = [(c['va'], c['va'] + c['size']) for c in (old_pl['cave'], new_pl['cave'])]
    code_seg = None
    for (va, old), (_, new) in zip(olds, news):
        n = max(len(old), len(new))
        live = np.frombuffer(snap.read(va, n), np.uint8)
        o = np.frombuffer(old.ljust(n, b'\0'), np.uint8)
        w = np.frombuffer(new.ljust(n, b'\0'), np.uint8)
        take = live == o
        take[len(old):len(new)] = True
        take[len(new):] = False
        out = np.where(take, w, live)
        inside = np.zeros(n, bool)
        for lo, hi in caves:                        # the cave: the new build's, whatever the run did there
            a, b = max(lo - va, 0), min(hi - va, len(new))
            if a < b:
                out[a:b] = w[a:b]
                inside[a:b] = True
                code_seg = (va, live, o)
        report['stock'] += int(((out != live) & ~inside).sum())
        snap.write(va, out.tobytes())
    if not caves:
        return report
    va, live, o = code_seg
    moves = []                                      # (old start, length, new start) of each carried span
    carried = set()                                 # the words (addresses) with carried bytes
    new_spans = spans(new_pl)
    for (key, name), (start, length) in spans(old_pl).items():
        a = start - va
        changed = live[a:a + length] != o[a:a + length]
        hit = new_spans.get((key, name))
        if hit is None or hit[1] != length:
            if changed.any():
                report['lost'].append((key, name, int(changed.sum())))
            continue
        at = hit[0]
        moves.append((start, length, at))
        if changed.any():
            cur = np.frombuffer(snap.read(at, length), np.uint8)
            snap.write(at, np.where(changed, live[a:a + length], cur).tobytes())
            report['carried'] += int(changed.sum())
            carried.update((at + int(i)) & ~3 for i in np.nonzero(changed)[0])
    if any(a != c for a, _, c in moves):
        report['moved'], report['stray'] = relocate(snap, moves, caves[0], news, sorted(carried))
    return report


def relocate(snap, moves, old_cave, news, carried=()):
    """Words that point into a moved span, Thumb bit or not, moved with it: in the snapshot's regions outside Entry 0's segments
    (which merge() made the new build's), and the words carried (addresses) into the new cave. -> (words moved, words still
    pointing into the old cave)."""
    import numpy as np
    moves.sort()
    starts = np.array([m[0] for m in moves], np.int64)
    ends = starts + np.array([m[1] for m in moves], np.int64)
    delta = np.array([m[2] - m[0] for m in moves], np.int64)
    olo, ohi = old_cave
    moved = stray = 0
    blocks = [(base, np.frombuffer(snap.read(base, size), '<u4').astype(np.int64), True) for base, size in snap.regions]
    blocks += [(at, np.array([snap.u32(at)], np.int64), False) for at in carried]
    for base, words, skip in blocks:
        target = words & ~1
        inside = (target >= olo) & (target < ohi)
        if skip:
            addr = base + 4 * np.arange(len(words), dtype=np.int64)
            for va, data in news:
                inside &= ~((addr >= va) & (addr < va + len(data)))
        if not inside.any():
            continue
        idx = np.nonzero(inside)[0]
        k = np.searchsorted(starts, target[idx], side='right') - 1
        ok = (k >= 0) & (target[idx] < ends[np.maximum(k, 0)])
        stray += int((~ok).sum())
        idx, k = idx[ok], k[ok]
        new = (words[idx] + delta[k]) & 0xffffffff
        changed = new != words[idx]
        for i, v in zip(idx[changed], new[changed]):
            snap.u32(base + 4 * int(i), int(v))
        moved += int(changed.sum())
    return moved, stray


def card(snap, hxf):
    """The eMMC's reads served from hxf's entries (as tools/hxf_ram.py puts them on the card): read(buf, sector, count) ->
    count * 512. Sectors outside every entry's partition read as zeros. snap.card_reads logs (sector, count)."""
    import hxf_ram
    folder = unavailable(snapshot_image.extracted, hxf)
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
    snap.stub(EMMC_READ, read)


# ---------------------------------------------------------------------------------------------------- MIDI in and the key queue

RECEIVE0 = 0x28d9b934               # MIDI receiver, port 0: (port, msg); checks the Base Channel, then MIDI receive 0x28d9b89c(msg + 4)
TICK_COUNT = 0x10081008            # the stock tick count (10 us a tick), the word the getter 0x28dadb9c reads and the ROM sleep adds to
MIDI_OUT = 0x28dacf6c               # (port, msg): the receiver's MIDI Thru send, which waits on a stream no task empties; stubbed (0)
KEY_QUEUE = 0x281f3db0              # the UI's key queue: [0] base, [4] size, [8] read offset, [0x10] read total, [0x1c] write total
KEY_COUNT, KEY_READ = 0x28db9a50, 0x28db9a74    # (queue) -> bytes queued; (queue, buf, n) -> n read: the drain 0x28db88a0's own calls
POST, REQUESTS = 0x28db8830, 0x28d93db4         # the UI event post (every listener of the event's class); the UI task's requests
EVENT_BUF = STACK_TOP + 0x180       # where drain_keys puts each event (scratch() puts at STACK_TOP + 0x100 by default)
BIG_STEPS = 20_000_000


def drain_keys(snap, limit=64):
    """Every event in the key queue posted, oldest first, as the drain task 0x28db88a0 does (KEY_COUNT, KEY_READ, then POST; the
    drain itself waits on its semaphore when the queue is empty, so it is not called) -> [(class, code, value)] posted. A post may
    queue more; more than limit events fails."""
    out = []
    for _ in range(limit):
        if snap.call(KEY_COUNT, KEY_QUEUE) < 8:
            return out
        assert snap.call(KEY_READ, KEY_QUEUE, EVENT_BUF, 8) == 8
        out.append(struct.unpack('<BBxxi', snap.read(EVENT_BUF, 8)))
        snap.call(POST, EVENT_BUF, steps=BIG_STEPS)
    raise AssertionError(f'the key queue still holds events after {limit}: {out[-4:]}')


REQUEST_WORD = 0x2812d27c            # the UI task's requests take it and clear it (docs/research/m4/home-screen.md)
BUS = 0x2845e954                    # the UI message bus: [0x10] its listener list, [0x14] the delivery, [0x24] the queued nodes


BUS_FREE = 0x28e1e514               # (pool BUS[0x18], node): the bus task 0x28e1e738 frees each node after its delivery


def deliver(snap, limit=64):
    """Every message queued on the UI message bus BUS handed to its listeners, oldest first, as the bus's task does (the post
    0x28e1e884 appends a node {next, prev, -, payload} at BUS + 0x24 and wakes that task, which no one runs here): each node
    unlinked, then the delivery 0x28e1e910(BUS[0x10], payload), which calls every listener (the UI's dispatcher 0x28d94ec8 through
    0x28d95489 among them: the deferred repaints, a knob's value, a setting's), then the node freed to its pool (BUS_FREE) as the bus
    task does -> how many were delivered."""
    head = BUS + 0x24
    for k in range(limit):
        node = snap.u32(head)
        if node == head:
            return k
        nxt, prv = snap.u32(node), snap.u32(node + 4)
        snap.u32(prv, nxt)
        snap.u32(nxt + 4, prv)
        snap.call(snap.u32(BUS + 0x14), snap.u32(BUS + 0x10), snap.u32(node + 0xc), steps=BIG_STEPS)
        snap.call(BUS_FREE, snap.u32(BUS + 0x18), node, steps=BIG_STEPS)      # the node back to its pool, as the bus task does
    raise AssertionError(f'the message bus still holds messages after {limit}')


def settle(snap, rounds=8):
    """The UI task's turns after an event: the bus's messages delivered, then its requests, until neither a message nor a request
    is left (a view's entry may ask for one more: 0x28d9615c re-requests the current view)."""
    for _ in range(rounds):
        k = deliver(snap)
        snap.call(REQUESTS, steps=BIG_STEPS)
        if not k and not snap.u32(REQUEST_WORD) and snap.u32(BUS + 0x24) == BUS + 0x24:
            return
    raise AssertionError(f'the UI still posts messages or requests after {rounds} rounds')


def midi_in(snap, channel, cc, value):
    """A Control Change from MIDI port 0 as the receiver task hands it over: msg {1, -, -, -, 3 (a CC), ..., [0xc] the channel
    0-based, [0xd] cc, [0xe] value} to RECEIVE0 (MIDI Thru's send stubbed), then drain_keys() and settle() -> the events
    posted."""
    if MIDI_OUT not in snap.stubs:
        snap.stub(MIDI_OUT, lambda m: m.reg('r0', 0))
    msg = bytearray(0x10)
    msg[0], msg[4], msg[0xc], msg[0xd], msg[0xe] = 1, 3, channel, cc, value
    snap.call(RECEIVE0, 0, snap.scratch(bytes(msg)), steps=BIG_STEPS)
    events = drain_keys(snap)
    settle(snap)
    return events


# -------------------------------------------------------------------------------------------------------------- the screen

FB0, FB_BYTES = 0x28d1ce98, 0x25800
VIEW_LISTS = (0x281f35b8, 0x281f3d2c)       # list A (the bottom half's views), list B (the top view's): docs/research/m4/home-screen.md


def screen(snap, fb=FB0, clear=False, steps=50_000_000):
    """The screen as the UI loop paints it: into fb (as the snapshot or the last paint left it, as the unit's buffers hold the
    frame before: a paint draws only what changed), the first active view of list A, then of list B, each paint(fb, view)
    -> RGB rows (240 x 320 x 3, numpy)."""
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
    return rgb(snap.read(fb, FB_BYTES))


def rgb(fb):
    """A frame buffer's bytes (RGB565, 320 columns of 240 pixels, each column bottom-up, blue in the high bits) -> RGB rows."""
    import numpy as np
    f = np.frombuffer(fb, '<u2').reshape(320, 240).T[::-1]
    return np.stack([(f & 31) * 255 // 31, (f >> 5 & 63) * 255 // 63, (f >> 11 & 31) * 255 // 31], -1).astype(np.uint8)
