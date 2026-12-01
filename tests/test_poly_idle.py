"""Poly Idle (HX_POLY_IDLE): tools/features/poly_idle.py, src/m4/poly_idle.s and io_mix.asm's //POLY lines (tools/patch_usbmon.py)."""
import os
import re
import struct
import sys

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [os.path.join(ROOT, 'tools', d) for d in ('', 'sharc')]
import block3  # noqa: E402
import patch_usbmon as pu  # noqa: E402
from features import poly_idle  # noqa: E402

MIX = {'HX_USB_MONITOR': '1', 'HX_IO_MIX': '1'}


def equs(path):
    return {k: v for k, v in re.findall(r'^\.equ (\w+), (\w+)', open(os.path.join(ROOT, path)).read(), re.M)}


def assembled(env, monkeypatch):
    for k in ('HX_POLY_IDLE', 'HX_DDR2_BENCH'):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    dm, pm = block3.place(pu.FLAG, env)
    return pu.pa.sasm.assemble(pu.dsp_asm(dm, pm, env), 'usb_monitor.asm')


def test_the_flag_is_the_code_past_the_outputs_levels():
    e = equs('src/sharc/io_mix.asm')
    assert pu.POLY_IDLE == int(e['N_XP']) + 2 + int(e['N_IN']) + int(e['N_ROWS']) == 40
    assert (pu.poly_code(False), pu.poly_code(True)) == (pu.LEVEL_BASE + 128 * 40, pu.LEVEL_BASE + 128 * 40 + 1)
    assert int(e['POLY_CNT'], 0) == 0x198 and int(e['ORIG_9C4E'], 0) == pu.POLY_PROC


def test_the_m4_codes_are_the_floats_of_the_dsp_codes():
    inc = poly_idle.inc([1, 2], 0x1234)['poly.inc']
    run, idle = (int(re.search(rf'\.equ {k}, (\w+)', inc).group(1), 0) for k in ('CODE_RUN', 'CODE_IDLE'))
    assert [struct.unpack('<f', struct.pack('<I', b))[0] for b in (run, idle)] == [pu.poly_code(False), pu.poly_code(True)]
    assert '.equ UM_CTX, 0x1234' in inc and '.hword 1, 2' in inc and '.equ POLY_COUNT, 2' in inc


def test_the_wrapper_comes_only_with_the_flag(monkeypatch):
    _, without = assembled(MIX, monkeypatch)
    _, with_ = assembled(MIX | {'HX_POLY_IDLE': '1'}, monkeypatch)
    assert 'ENTRY_9C4E' not in without and 'X_POLY' not in without
    assert block3.in_ddr2(type('S', (), {'kind': 'pm', 'addr': with_['ENTRY_9C4E']})) and 'X_POLY' in with_


def test_the_flag_needs_the_output_mixer(monkeypatch):
    with pytest.raises(SystemExit, match='needs HX_IO_MIX'):
        assembled({'HX_USB_MONITOR': '1', 'HX_POLY_IDLE': '1'}, monkeypatch)


@pytest.mark.firmware
def test_the_models_are_every_one_whose_graph_holds_the_engine():
    if not os.environ.get('HX_STOMP_HXF'):
        pytest.skip('HX_STOMP_HXF is not set')
    import entry4_blob as e4b
    pa = pu.pa
    l6, _ = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])
    e3 = pa.parse_entry3_full(pa.get_entry_swapped(l6, 3))
    e4 = pa.get_entry_swapped(l6, 4)
    w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
    b0 = e4b.blob(w4, 0)

    def prims(t, seen):
        if not 0x600000 <= t < 0x601000:
            return {t}
        if t in seen:
            return set()
        seen.add(t)
        c = e4b.parse_composite(b0, t)
        return set().union(*(prims(m['type_id'], seen) for m in (c['members'] if c else []) if m['type_id'] not in (0, 0xffffffff)))

    users = set()
    for m in e3['models']:
        bi = m['blob_index']
        if 0 < bi < len(e4b.directory(w4)) and any(
                pu.POLY in prims(t, set()) for _, t, _, _ in e4b.nodes(e4b.blob(w4, bi)) if t not in (0, 0xffffffff)):
            users.add(m['name'])
    assert users == set(poly_idle.POLY_MODELS)
    assert len(set(poly_idle.poly_names(pa.get_entry_swapped(l6, 3)))) == len(poly_idle.POLY_MODELS)


@pytest.mark.firmware
def test_the_engine_enters_the_stock_thunk_in_stock():
    if not os.environ.get('HX_STOMP_HXF'):
        pytest.skip('HX_STOMP_HXF is not set')
    pa = pu.pa
    l6, _ = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])
    e = pa.l6ia.parse(l6)[2]
    _, ent = pa.registry_entry(l6[e['payload_off']:e['payload_off'] + e['payload_len']], pu.POLY)
    assert ent[5] == pu.POLY_PROC
