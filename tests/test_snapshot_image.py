"""The snapshot emulator's build side (tools/snapshot_image.py, tools/patch_menu.py's placement record) and its overlay
(tests/snapemu.py merge): what runs without a snapshot of the unit. The snapshot tests themselves (tests/test_snapshot_*.py) skip
without one."""
import json
import os
import struct

import pytest

import features
import snapshot_image as si


def test_the_placement_record_has_every_module_and_block_of_the_cave(tmp_path):
    firmware = pytest.importorskip('firmware')
    import patch_menu as pm
    out = tmp_path / 'symbols.json'
    pm.menu_entries(firmware.stock_entry, env={'HX_BPM': '1', 'HX_TUNER': '1', 'HX_SYMBOLS': str(out)})
    rec = json.loads(out.read_text())
    cave = rec['cave']
    assert {'bpm', 'tuner'} <= set(rec['features'])
    blocks = sorted(rec['blocks'])
    assert blocks[0][0] >= cave['va'] and all(a + n <= b for (a, n, _), (b, _, _) in zip(blocks, blocks[1:]))
    assert blocks[-1][0] + blocks[-1][1] <= cave['va'] + cave['size']
    keys = [k for _, _, k in blocks]
    assert len(keys) == len(set(keys)), 'each block named once'
    for path, m in rec['modules'].items():
        assert [m['va'], m['size'], path] in rec['blocks']
        assert rec['symbols'][os.path.basename(path)] == {k: m['va'] + v for k, v in m['symbols'].items()}
    assert any(k.startswith('chain 0x') for k in keys), 'the shared hooks by site'


def test_the_build_key_follows_the_flags_and_the_m4_sources_but_not_the_dsp_ones(tmp_path):
    for d in ('tools/features', 'src/m4', 'src/sharc'):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / 'build.py').write_text('x')
    (tmp_path / 'src/m4/a.s').write_text('nop')
    (tmp_path / 'src/sharc/b.asm').write_text('nop;')
    k = si.key({'HX_BPM': '1'}, str(tmp_path))
    assert si.key({'HX_BPM': '1', 'HX_TUNER': '1'}, str(tmp_path)) != k
    (tmp_path / 'src/sharc/b.asm').write_text('nop; nop;')
    assert si.key({'HX_BPM': '1'}, str(tmp_path)) == k
    (tmp_path / 'src/m4/a.s').write_text('nop\nnop')
    assert si.key({'HX_BPM': '1'}, str(tmp_path)) != k


def test_a_build_drops_the_callers_hx_variables(monkeypatch, tmp_path):
    monkeypatch.setenv('HX_SPLASH_TEXT', 'hello')
    monkeypatch.setenv('HX_M4_CACHE', 'web.json')
    env = si.build_env({'HX_BPM': '1'}, str(tmp_path))
    assert 'HX_SPLASH_TEXT' not in env and 'HX_M4_CACHE' not in env
    assert env['HX_BPM'] == '1' and env['HX_ZLEVEL'] == '0' and env['HX_SYMBOLS'].endswith('symbols.json')


def test_parse_flags_adds_overrides_and_drops():
    f = si.parse_flags(['HX_NAM_SLOTS=2', 'HX_MEM_READ=', 'HX_POLY_IDLE=1'])
    assert f['HX_NAM_SLOTS'] == '2' and 'HX_MEM_READ' not in f and f['HX_POLY_IDLE'] == '1' and f['HX_TUNER'] == '1'
    with pytest.raises(SystemExit):
        si.parse_flags(['TUNER=1'])


def test_the_snapshot_builds_have_hx_mem_read_and_capture_needs_it():
    assert si.DEFAULT_FLAGS['HX_MEM_READ'] == '1'
    from features import mem_read
    assert features.flags(mem_read) == ('HX_MEM_READ',)


class FakeSnap:
    """Memory for merge(): one region at 0x1000."""

    def __init__(self, data):
        self.mem, self.regions = bytearray(data), [(0x1000, len(data))]

    def read(self, va, n):
        return bytes(self.mem[va - 0x1000:va - 0x1000 + n])

    def write(self, va, data):
        self.mem[va - 0x1000:va - 0x1000 + len(data)] = data

    def u32(self, va, value=None):
        if value is None:
            return struct.unpack_from('<I', self.mem, va - 0x1000)[0]
        struct.pack_into('<I', self.mem, va - 0x1000, value)


def test_merge_keeps_stock_state_takes_the_new_cave_carries_module_state_and_moves_pointers(monkeypatch):
    pytest.importorskip('unicorn')
    import snapemu
    monkeypatch.setattr(si, 'segments', lambda e0: e0)
    stock_old = bytes(range(16))
    stock_new = bytearray(stock_old)
    stock_new[2] = 0x99                                 # a new build's patch of stock code
    old_pl = {'cave': {'va': 0x1110, 'size': 0x10},
              'modules': {'a.s': {'va': 0x1110, 'size': 8, 'symbols': {'a': 0, 'a_var': 4}},
                          'b.s': {'va': 0x111c, 'size': 4, 'symbols': {'b': 0}}},
              'blocks': [[0x1110, 8, 'a.s'], [0x1118, 4, 'HXtra#0'], [0x111c, 4, 'b.s']]}
    new_pl = {'cave': {'va': 0x1110, 'size': 0x18},
              'modules': {'a.s': {'va': 0x1114, 'size': 8, 'symbols': {'a': 0, 'a_var': 4}},
                          'b.s': {'va': 0x1120, 'size': 8, 'symbols': {'b': 0}}},
              'blocks': [[0x1110, 4, 'x#0'], [0x1114, 8, 'a.s'], [0x111c, 4, 'HXtra#0'], [0x1120, 8, 'b.s']]}
    old_cave, new_cave = bytes([0xa0 + i for i in range(16)]), bytes([0xc0 + i for i in range(24)])
    mem = bytearray(0x1000)
    mem[0x100:0x120] = stock_old + old_cave
    mem[0x105] = 0xee                                   # stock state the run changed
    struct.pack_into('<I', mem, 0x114, 0x1119)          # a_var: a pointer (Thumb) into the old HXtra#0 block
    mem[0x11c] ^= 0xff                                  # b.s state, which the new b.s (another size) cannot take
    struct.pack_into('<4I', mem, 0x400, 0x1114, 0x1111, 0x1119, 0x111d)
    s = FakeSnap(mem)
    report = snapemu.merge(s, [(0x1100, stock_old + old_cave)], [(0x1100, bytes(stock_new) + new_cave)], old_pl, new_pl)
    assert s.read(0x1100, 16) == bytes(stock_new[:5]) + b'\xee' + bytes(stock_new[6:])
    want = bytearray(new_cave)
    want[8:12] = struct.pack('<I', 0x111d)              # a_var carried to the new a.s, its pointer moved with HXtra#0
    assert s.read(0x1110, 24) == want
    assert struct.unpack('<4I', s.read(0x1400, 16)) == (0x1118, 0x1115, 0x111d, 0x111d)
    assert report == {'stock': 1, 'carried': 4, 'lost': [('b.s', 'b', 1)], 'moved': 4, 'stray': 1}


def test_merge_without_placements_merges_every_byte_as_stock(monkeypatch):
    pytest.importorskip('unicorn')
    import snapemu
    monkeypatch.setattr(si, 'segments', lambda e0: e0)
    s = FakeSnap(bytes(0x200) + b'\1\2\3\4' + bytes(0xdfc))
    s.write(0x1201, b'\7')
    report = snapemu.merge(s, [(0x1200, b'\1\2\3\4')], [(0x1200, b'\5\6\7\0\x09')])
    assert s.read(0x1200, 5) == b'\5\7\7\0\x09' and report['stock'] == 4
