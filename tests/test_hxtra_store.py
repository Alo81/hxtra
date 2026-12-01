"""tools/features/hxtra_store.py and src/m4/hxtra_store.s in unicorn (tests/m4emu.py), against a fake of the stock fixed-slot store:
loading a good, an empty, a bad, a short and a foreign file; put and get (new, the same bytes, other bytes in place, another length,
full, bad tags); saves only when a put changed something and only to file 7, with the header and CRC; a failed save tried again;
records of unknown tags kept; and the hooks."""
import struct
import zlib

import features
import setting_ids
from features import hxtra_store as hs

MODS = features.load()
IDS = setting_ids.by_name()
MOD = 0x28e60000
BUF = 0x28700000                    # the caller's buffers
_code = []


def pack(records, version=1, magic=b'HXst', crc=None):
    body = b''.join(bytes([t, len(d)]) + d for t, d in records)
    return magic + bytes([version, 0]) + struct.pack('<HI', len(body), zlib.crc32(body) if crc is None else crc) + body


class Store:
    """The module in an M4 with a fake store: self.files[id] holds a file's bytes (absent: never written); self.fail_write makes
    the next write fail; self.opens logs (id, mode)."""

    def __init__(self, m4emu, file=None):
        if not _code:
            _code.append(m4emu.assemble(hs.MODULE, MODS, IDS, inc=hs.inc()))
        code, self.sym = _code[0]
        self.m = m4emu.M4(code, MOD)
        self.files = {} if file is None else {hs.FILE: file}
        self.handles, self.opens, self.fail_write = {}, [], False
        self.m.stub(hs.OPEN, self._open)
        self.m.stub(hs.READ, self._read)
        self.m.stub(hs.WRITE, self._write)
        self.m.stub(hs.CLOSE, self._close)

    def _open(self, m):
        fs, fid, mode, h = (m.reg(f'r{i}') for i in range(4))
        assert fs == hs.FS and m.stack_args(1) == [0]
        assert m.read(h, 0x54) == bytes(0x54), 'a zeroed handle'
        self.opens.append((fid, mode))
        data = self.files.get(fid, b'')
        self.handles[h] = [mode, fid, data, 0, b'']
        m.u32(h + 0x30, len(data) if mode == 0 else 0)
        m.reg('r0', 1 if data or mode else 0)

    def _read(self, m):
        h, buf, n = m.reg('r0'), m.reg('r1'), m.reg('r2')
        mode, fid, data, pos, _ = self.handles[h]
        part = data[pos:pos + n]
        m.write(buf, part)
        self.handles[h][3] += len(part)
        m.reg('r0', len(part))

    def _write(self, m):
        h, buf, n = m.reg('r0'), m.reg('r1'), m.reg('r2')
        if self.fail_write:
            self.fail_write = False
            m.reg('r0', -0xd2)
            return
        self.handles[h][4] += m.read(buf, n)
        m.reg('r0', n)

    def _close(self, m):
        mode, fid, data, pos, written = self.handles.pop(m.reg('r0'))
        if mode == 1 and written:
            self.files[fid] = written
        m.reg('r0', 0)

    def call(self, name, *args):
        return self.m.call(MOD + self.sym[name], *args)

    def load(self):
        self.call('hs_load')

    def save(self):
        self.call('hs_save')

    def put(self, tag, data):
        self.m.write(BUF, data)
        r = self.call('hs_put', tag, BUF, len(data))
        return r - (1 << 32) if r >> 31 else r

    def get(self, tag, size=255):
        self.m.write(BUF + 0x400, bytes(size))
        n = self.call('hs_get', tag, BUF + 0x400, size)
        n = n - (1 << 32) if n >> 31 else n
        return None if n < 0 else self.m.read(BUF + 0x400, min(n, size))

    def status(self):
        flags, status = struct.unpack('<Ii', self.m.read(MOD + self.sym['hs_data'], 8))
        return flags, status


def test_a_good_file_loads_and_reads_back(m4emu):
    s = Store(m4emu, pack([(1, b'abc'), (9, b''), (200, bytes(range(40)))]))
    s.load()
    assert s.status() == (1, 1)
    assert s.get(1) == b'abc' and s.get(9) == b'' and s.get(200) == bytes(range(40)) and s.get(2) is None
    assert s.get(200, size=5) == bytes(range(5))
    assert s.opens == [(7, 0)]


def test_a_missing_or_empty_file_starts_empty_and_a_put_writes_it(m4emu):
    s = Store(m4emu)
    s.load()
    assert s.status() == (1, 0) and s.get(1) is None
    s.save()
    assert s.opens == [(7, 0)], 'nothing changed: no write'
    assert s.put(5, b'\x01\x02') == 0
    s.save()
    assert s.files[7] == pack([(5, b'\x01\x02')])
    assert s.opens[-1] == (7, 1)
    s.save()
    assert s.opens.count((7, 1)) == 1, 'saved once'


def test_a_bad_file_starts_empty_and_is_overwritten(m4emu):
    for bad in (pack([(1, b'x')], crc=1), pack([(1, b'x')], magic=b'nope'), b'HXst\x01', pack([(1, b'xyz')])[:-1]):
        s = Store(m4emu, bad)
        s.load()
        assert s.status() == (1, -1) and s.get(1) is None
        s.put(3, b'y')
        s.save()
        assert s.files[7] == pack([(3, b'y')])


def test_a_foreign_version_is_left_alone(m4emu):
    newer = pack([(1, b'x')], version=2)
    s = Store(m4emu, newer)
    s.load()
    assert s.status() == (1 | 4, 2) and s.get(1) is None
    assert s.put(1, b'z') == -1
    s.save()
    assert s.files[7] == newer and (7, 1) not in s.opens


def test_puts_replace_in_place_resize_and_keep_unknown_tags(m4emu):
    s = Store(m4emu, pack([(1, b'aa'), (77, b'unknown'), (2, b'bbb')]))
    s.load()
    assert s.put(2, b'bbb') == 0
    s.save()
    assert (7, 1) not in s.opens, 'the same bytes: nothing to save'
    assert s.put(2, b'BBB') == 0
    s.save()
    assert s.files[7] == pack([(1, b'aa'), (77, b'unknown'), (2, b'BBB')])
    assert s.put(1, b'longer one') == 0
    s.save()
    assert s.files[7] == pack([(77, b'unknown'), (2, b'BBB'), (1, b'longer one')])
    assert s.get(77) == b'unknown' and s.get(1) == b'longer one'


def test_a_put_that_does_not_fit_changes_nothing(m4emu):
    s = Store(m4emu)
    s.load()
    assert s.put(1, bytes(255)) == 0 and s.put(2, bytes(250)) == 0           # 257 + 252 = 509 of 512
    assert s.put(3, b'ab') == -1 and s.put(1, bytes(255)) == 0                 # 513: no; the same: yes
    assert s.put(2, bytes(254)) == -1 and s.get(2) == bytes(250)
    assert s.put(2, bytes(1)) == 0 and s.put(3, bytes(200)) == 0


def test_bad_tags_and_lengths_are_refused(m4emu):
    s = Store(m4emu)
    s.load()
    assert s.put(0, b'x') == -1
    s.m.write(BUF, b'x')
    assert s.call('hs_put', 256, BUF, 1) == 0xffffffff
    assert s.call('hs_put', 1, BUF, 256) == 0xffffffff


def test_a_failed_save_is_tried_again(m4emu):
    s = Store(m4emu)
    s.load()
    s.put(4, b'k')
    s.fail_write = True
    s.save()
    assert 7 not in s.files
    s.save()
    assert s.files[7] == pack([(4, b'k')])


def test_the_hooks_and_the_file():
    assert hs.SECTORS == (0x1ee9f, 0x1eeb3) and hs.FILE == 7
    assert (hs.BOOT_READ1, hs.READ1) == (0x28e206f6, 0x28de9c8c)
    assert (hs.SAVE_JOB_LIT, hs.SAVE_JOB) == (0x28e1ef5c, 0x28e1ee69)
    assert hs.MAX % 4 == 0 and hs.MAX <= 5108 - 12
