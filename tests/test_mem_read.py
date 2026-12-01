"""tools/features/mem_read.py, src/m4/mem_read.s, tools/hx_memread.py: the command's registration and its reply of the memory asked
for run in tests/m4emu.py against a model of the editor's reply functions; the host's requests; the build on the stock firmware."""
import struct

import msgpack
import pytest

import features
import hx_memread as hm
import usb_commands
from features import mem_read as mr
from firmware import branch_target, menu_entry0, reader, stock_e0

REGISTER, NO_PARAMS = 0x28e165f0, 0x28e19205
WRITER, PREFIX_LEN, PREFIX, PREFIX_RESET, REPLY_HEAD = 0x28e157c8, 0x28e157ec, 0x28e15810, 0x28e15834, 0x28e15878
LOCK, UNLOCK = 0x28e24c00, 0x28e24bb0
MOD = 0x28e60000
STREAM, VTABLE, WRITER_OBJ, COUNT, PREFIX_BUF = 0x28f80000, 0x28f80100, 0x28f80200, 0x28f80300, 0x28f80400
WRITE, FINISH, WRITER_FN = 0x28f90000, 0x28f90010, 0x28f90020
REQUEST, BYTES = 0x28f81000, 0x28f82001         # the request's bytes at an odd address, as a parameter may be
DATA = 0x28100000
_code = {}


class Editor:
    """mem_read.s in the M4 with the editor's reply functions modelled: the prefix they build, a stream that collects writes."""

    def __init__(self, m4emu, text, sym):
        self.sym, self.out, self.prefix, self.locked, self.writes, self.finished = sym, b'', b'', False, [], 0
        self.m = m = m4emu.M4(text, MOD)
        m.map(0x10080000, 0x12000)
        m.map(0x10400000, 0x10000)
        m.map(0x20000000, 0x10000)
        m.map(0x29000000, 0x1000000)                # the SDRAM's upper 16 MB (m4emu maps the lower)
        m.u32(STREAM, VTABLE)
        m.u32(VTABLE + 4, WRITE | 1)
        m.u32(VTABLE + 0xc, FINISH | 1)
        m.write(WRITER_OBJ, struct.pack('<II', 0x1234, WRITER_FN | 1))
        m.stub(WRITER, lambda m: self.service(m, WRITER_OBJ))
        m.stub(PREFIX_LEN, lambda m: self.service(m, COUNT))
        m.stub(PREFIX, lambda m: self.service(m, PREFIX_BUF))
        m.stub(PREFIX_RESET, self.reset)
        m.stub(REPLY_HEAD, self.head)
        m.stub(WRITER_FN, lambda m: self.add(m.read(m.reg('r1'), m.reg('r2'))))
        m.stub(LOCK, lambda m: self.lock(m, True))
        m.stub(UNLOCK, lambda m: self.lock(m, False))
        m.stub(WRITE, self.write)
        m.stub(FINISH, self.finish)
        m.stub(REGISTER, lambda m: m.reg('r0', 0))

    def service(self, m, ret):
        assert m.reg('r0') == 6, 'the editor service'
        m.reg('r0', ret)

    def reset(self, m):
        self.prefix = b''
        m.u32(COUNT, 0)

    def add(self, data):
        self.m.write(PREFIX_BUF + len(self.prefix), data)
        self.prefix += data
        self.m.u32(COUNT, len(self.prefix))

    def head(self, m):
        assert m.reg('r0') == WRITER_OBJ and m.reg('r2') == 0
        self.add(bytes([0x83, 0x66, 0xcd]) + struct.pack('>H', m.reg('r1')) + bytes([0x67, 0, 0x68]))

    def lock(self, m, on):
        assert m.reg('r0') == STREAM - 8 and self.locked != on
        self.locked = on

    def write(self, m):
        assert m.reg('r0') == STREAM and self.locked, 'writes hold the stream lock'
        self.writes.append(m.reg('r2'))
        self.out += m.read(m.reg('r1'), m.reg('r2'))
        m.reg('r0', m.reg('r2'))

    def finish(self, m):
        assert m.reg('r0') == STREAM and m.reg('r1') == 0 and self.locked
        self.finished += 1
        m.reg('r0', 0)

    def raw(self, params, seq=7):
        """mr_cmd's result for a request whose parameter is params, as the dispatcher hands it over."""
        self.out, self.writes = b'', []
        blob = msgpack.packb({0x66: seq, 0x64: mr.CMD, 0x65: params}, use_bin_type=False)
        at = len(blob) - len(msgpack.packb(params, use_bin_type=False))
        self.m.write(BYTES, blob)
        self.m.write(REQUEST, struct.pack('<IIIH', BYTES, len(blob), at, seq))
        r = self.m.call(MOD + self.sym['mr_cmd'], STREAM, REQUEST)
        return r - (1 << 32) if r & 0x80000000 else r

    def read(self, addr, n, seq=7):
        """The bytes the reply to a read of n at addr carries."""
        assert self.raw(struct.pack('<II', addr, n), seq) == 0
        assert not self.locked and self.finished
        a, s, k = struct.unpack_from('<HHI', self.out)
        assert (a, s, k) == (0, 6, len(self.out) - 8), 'the message header: the reply, the editor, the length'
        rep = msgpack.unpackb(self.out[8:], raw=True, strict_map_key=False)
        assert rep[0x66] == seq and rep[0x67] == 0
        assert self.out[8 + len(self.prefix) - 5] == 0xc6, 'bin32, whatever the length'
        return rep[0x68]


@pytest.fixture
def editor(m4emu, monkeypatch):
    monkeypatch.setattr(m4emu, 'STEPS', 5_000_000)
    if 'mem' not in _code:
        _code['mem'] = m4emu.assemble('src/m4/mem_read.s', features.load(), {}, inc={'usb.inc': usb_commands.inc('mem_read')})
    return Editor(m4emu, *_code['mem'])


def pattern(n, seed=0):
    return bytes((k * 7 + seed + (k >> 8)) & 0xff for k in range(n))


# --- the command, in the M4 ---

def test_register_adds_the_command_that_replies_itself(editor):
    editor.m.call(MOD + editor.sym['mr_register'])
    (cmd, desc, _, _), = editor.m.calls(REGISTER)
    assert cmd == mr.CMD == hm.CMD == 0x50
    assert struct.unpack('<3I', editor.m.read(desc, 12)) == (MOD + editor.sym['mr_cmd'] | 1, NO_PARAMS | 1, 0)


@pytest.mark.parametrize('addr, n', [(DATA, 4), (DATA + 1, 3), (DATA, 1024), (DATA + 2, 1500), (DATA, hm.MAX),
                                     (DATA + 3, hm.MAX)], ids=['word', 'odd', 'chunk', 'unaligned', 'max', 'max-odd'])
def test_the_reply_carries_the_bytes_asked_for(editor, addr, n):
    data = pattern(hm.MAX + 8)
    editor.m.write(DATA, data)
    assert editor.read(addr, n, seq=0x1234) == data[addr - DATA:addr - DATA + n]
    assert max(editor.writes[2:]) <= 1024, 'in chunks after the header and the prefix'


def test_each_region_reads_to_its_end(editor):
    for base, size, _ in hm.REGIONS:
        if base == 0x10000000:
            continue                                        # m4emu maps the 0x10000000 segment as the image's: see below
        editor.m.write(base + size - 16, pattern(16, base >> 16))
        assert editor.read(base + size - 16, 16) == pattern(16, base >> 16)
    editor.m.write(0x28ffff00, pattern(512, 3))
    assert editor.read(0x28ffff00, 512) == pattern(512, 3), "across the SDRAM's two halves"


@pytest.mark.parametrize('addr, n', [(DATA, 0), (DATA, hm.MAX + 1), (0x40008000, 4), (0x2a000000 - 2, 4), (0x0, 4),
                                     (0x1001fffc, 0x100), (0x10020000, 4), (0xfffffff0, 0x20), (0x20010000, 1)],
                         ids=['empty', 'too-long', 'peripheral', 'past-sdram', 'zero', 'past-sram1', 'gap', 'wrap', 'past-ahb'])
def test_a_read_outside_the_ranges_is_refused_and_nothing_sent(editor, addr, n):
    assert editor.raw(struct.pack('<II', addr, n)) == -3
    assert editor.out == b'' and not editor.locked


@pytest.mark.parametrize('params', [b'', bytes(7), bytes(9), 5, None, [DATA, 4]], ids=['empty', 'short', 'long', 'int', 'nil', 'list'])
def test_a_parameter_that_is_not_8_bytes_is_refused(editor, params):
    assert editor.raw(params) == -3 and editor.out == b''


@pytest.mark.parametrize('head', [b'\xc4\x08', b'\xd9\x08'], ids=['bin8', 'str8'])
def test_bin8_and_str8_are_taken_too(editor, head):
    editor.m.write(DATA, pattern(16))
    blob = msgpack.packb({0x66: 1, 0x64: mr.CMD}, use_bin_type=False)
    blob = bytes([blob[0] + 1]) + blob[1:] + b'\x65' + head + struct.pack('<II', DATA, 16)
    editor.m.write(BYTES, blob)
    editor.m.write(REQUEST, struct.pack('<IIIH', BYTES, len(blob), len(blob) - 10, 1))
    assert editor.m.call(MOD + editor.sym['mr_cmd'], STREAM, REQUEST) == 0
    assert msgpack.unpackb(editor.out[8:], raw=True, strict_map_key=False)[0x68] == pattern(16)


# --- the host ---

class FakeEd:
    def __init__(self, mem):
        self.mem, self.asked = mem, []

    def request(self, cmd, params=None, timeout=None):
        addr, n = struct.unpack('<II', params)
        self.asked.append((cmd, addr, n))
        return self.mem[addr - 0x28000000:addr - 0x28000000 + n]


class FakeCtl:
    def __init__(self, mem):
        self.ed = FakeEd(mem)


def test_a_read_goes_in_requests_of_at_most_max():
    mem = pattern(3 * hm.MAX)
    ctl = FakeCtl(mem)
    assert hm.read(ctl, 0x28000010, 2 * hm.MAX + 5) == mem[0x10:0x10 + 2 * hm.MAX + 5]
    assert ctl.ed.asked == [(0x50, 0x28000010, hm.MAX), (0x50, 0x28010010, hm.MAX), (0x50, 0x28020010, 5)]


def test_a_snapshot_writes_each_region_and_a_list_of_them(tmp_path):
    import json
    ctl = FakeCtl(pattern(0x3000))
    meta = hm.snapshot(ctl, tmp_path, [(0x28000000, 0x2000, 'a'), (0x28002000, 0x1000, 'b')], log=lambda s: None)
    assert (tmp_path / '28002000.bin').read_bytes() == pattern(0x3000)[0x2000:]
    assert json.loads((tmp_path / 'snapshot.json').read_text())['regions'] == meta['regions']
    assert [r['file'] for r in meta['regions']] == ['28000000.bin', '28002000.bin']


def test_the_regions_are_the_ranges_the_unit_takes():
    import os
    import re
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'm4', 'mem_read.s')).read()
    ranges = [(int(a, 16), int(b, 16)) for a, b in re.findall(r'\.word (0x[0-9a-f]+), (0x[0-9a-f]+)', src)]
    assert sorted(ranges) == sorted((b, b + n) for b, n, _ in hm.REGIONS)


# --- the build, on the stock firmware ---

@pytest.mark.firmware
def test_build_registers_the_command_after_the_editors():
    e0 = stock_e0()
    stock = reader(e0)
    for va, code, _ in mr.CALLED:
        assert stock(va, len(bytes.fromhex(code))) == bytes.fromhex(code)
    assert branch_target(mr.REGISTER_ALL_CALL, stock(mr.REGISTER_ALL_CALL, 4)) == mr.REGISTER_ALL
    new, on = menu_entry0(e0, None, {'HX_MEM_READ': '1', 'HX_USB_INPUT': '1', 'HX_SCREEN_MIRROR': '1'})
    assert {features.name(m) for m in on} >= {'mem_read', 'usb_input', 'screen_mirror'}
    assert reader(new)(mr.REGISTER_ALL_CALL, 4) != stock(mr.REGISTER_ALL_CALL, 4)
    assert 'mem_read' not in [features.name(m) for m in menu_entry0(e0, None, {})[1]], 'opt-in'


def test_the_web_page_does_not_offer_it():
    import m4cache
    assert mr.FLAG not in m4cache.web_flags() + m4cache.web_options() + m4cache.web_dsp()


def test_no_web_build_or_release_has_it():
    """A snapshot holds the firmware and the unit's settings: HX_MEM_READ is for a checkout's test builds only. The page builds
    the cache's combinations (m4cache.combos, which tools/release.py attaches to a release) with its own checkboxes' flags
    (web/index.html data-option, data-dsp; web/firmware-worker.js drops every other HX_ variable first)."""
    import os
    import re
    import m4cache
    assert mr.WEB is False
    assert not any(mr.FLAG in c for c in m4cache.combos())
    web = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
    page = open(os.path.join(web, 'index.html'), encoding='utf-8').read()
    worker = open(os.path.join(web, 'firmware-worker.js'), encoding='utf-8').read()
    assert mr.FLAG not in page and mr.FLAG not in worker
    assert set(re.findall(r'data-(?:option|dsp)="(HX_\w+)"', page)) == set(m4cache.web_options() + m4cache.web_dsp())
    assert "for k in [k for k in os.environ if k.startswith('HX_')]: del os.environ[k]" in worker
