"""tools/unit/models.py: the preset model IDs, names, costs and parameter layouts it reads from the stock firmware."""
import functools
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'unit'))
import models  # noqa: E402


@functools.lru_cache(maxsize=1)
def ms():
    if not os.environ.get("HX_STOMP_HXF"):
        pytest.skip("HX_STOMP_HXF is not set")
    return models.load()


@pytest.mark.firmware
def test_preset_ids_name_the_models_presets_hold():
    m = ms()
    assert m[504]['name'] == 'HD2_LooperOneSwitchMono' and m[505]['name'] == 'HD2_LooperOneSwitchStereo'
    assert m[575]['name'] == 'L6SPB_PolyWham' and m[575]['cost'] == 4000           # docs/research/sharc/ddr2-speed.md round 1
    assert m[287]['name'] == 'HD2_DelayDualDelayStereo'


@pytest.mark.firmware
def test_blocks_match_the_units_layout():
    m = ms()
    loop = models.block(m[505])                      # as the unit stored a fresh 1 Switch Looper (2026-11-30)
    assert loop == {19: 7, 20: {8: 505, 9: 22, 10: True, 7: {2: 4, 3: 4, 4: [0.0, 0.0, 20.0, 20000.0]}}}
    dd = models.block(m[287])[20]                    # Dual Delay: 17 values and Trails, kind 8 counting one fewer
    assert dd[9] == 8 and dd[11][2] == 18 and dd[11][3] == 17 and dd[11][4][-1] is False
    pitch = models.block(m[297])[20][11][4]
    assert pitch[0] == 7 and isinstance(pitch[0], int)              # Interval's default, an int stored as float bits


@pytest.mark.firmware
def test_an_amp_with_a_cab_half_takes_its_kind():
    m = ms()
    amp = next(x for x in m.values() if x['category'] == 'amp')
    ir_cab = next(x for x in m.values() if x['category'] == 'cab_ir_interp')
    b = models.block(amp, cab=ir_cab)[20]
    assert b[9] == 33 and b[24][26] == ir_cab['id']


@pytest.mark.firmware
def test_flagged_models_are_kind_24_without_trails():
    m = ms()
    pp = models.block(m[573])[20]                    # Poly Pitch: the unit rewrote kind 1 to 24 (2026-11-30)
    assert pp[9] == 24 and pp[11][2] == len(m[573]['params']) == pp[11][3]
    assert models.block(m[575])[20][9] == 1          # Poly Wham is not flagged
    assert sum(x['flagged'] for x in m.values()) == 15


@pytest.mark.firmware
def test_testpresets_build_from_base():
    import json
    import testpresets
    m = ms()
    base = json.load(open(os.path.join(testpresets.PRESETS_DIR, 'base.json'), encoding='utf-8'))
    out = testpresets.build('delays_reverb', m, base)
    grid = out['preset']['0']['22']
    assert [e['19'] for e in grid] == [0, 6, 6, 6, 8, 8, 8, 8, 8, 1, 2, 8, 8, 8, 8, 8, 8, 8, 8, 3]
    assert grid[2]['20']['11']['4'][1] == pytest.approx(0.7) and grid[2]['20']['11']['4'][1] != 0.7   # float32
