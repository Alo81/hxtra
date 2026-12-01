"""tools/patch_coldmove.py (HX_COLD_MOVE=1) and tools/block3.py's use of the Block 0 words it frees."""
import functools
import os
import sys

import pytest

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', d) for d in ('', 'sharc')]
import block3  # noqa: E402
import patch_coldmove as pc  # noqa: E402
import visa_dis as vd  # noqa: E402

EVERY = {f: '1' for f, _ in block3.FEATURES}
COLD = {block3.COLD: '1'}


@functools.lru_cache(maxsize=1)
def stock():
    if not os.environ.get('HX_STOMP_HXF'):
        pytest.skip('HX_STOMP_HXF is not set')
    return vd.load()


@functools.lru_cache(maxsize=1)
def moved():
    """(the stock L6IA, the same with the move) and the moved image parsed."""
    import patch_amp as pa
    data, _ = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])
    out = pc.patch_coldmove(data, stock(), log=lambda *a: None)
    return data, out, vd.parse_entry2(e2(out))


def e2(l6):
    import patch_amp as pa
    e = pa.l6ia.parse(l6)[2]
    return l6[e['payload_off']:e['payload_off'] + e['payload_len']]


def ddr2_isa(img, a):
    u = [(img.dm[(3 * a + j) // 2] >> 16 * ((3 * a + j) & 1)) & 0xffff for j in range(3)]
    return u[0] | u[1] << 16 | u[2] << 32


# ---- block3: placement with the move

def test_without_the_move_nothing_goes_to_block_0():
    assert block3.b0_place(EVERY) == {}
    assert all(block3.cost_in(f, EVERY) == block3.cost(f) for f in EVERY)


def test_the_largest_code_that_fits_goes_to_block_0():
    assert block3.B0 == (0x8c462, 0x8c5b2) and block3.B0[0] % 2 == 0
    assert block3.b0_place(EVERY | COLD) == {'HX_GR': 0x8c462}                 # 289 instructions of 336
    assert block3.b0_place({'HX_CLICK': '1', 'HX_FX_GATE': '1'} | COLD) == {'HX_CLICK': 0x8c462, 'HX_FX_GATE': 0x8c462 + 142}
    for env in ({'HX_GR': '1'}, EVERY, {'HX_CLICK': '1', 'HX_FX_GATE': '1', 'HX_GATE_SC': '1'}):
        at = sorted((a, a + block3.size(f)[1]) for f, a in block3.b0_place(env | COLD).items())
        assert all(b <= c for (_, b), (c, _) in zip(at, at[1:])) and (not at or at[-1][1] <= block3.B0[1])


def test_a_feature_in_block_0_keeps_only_its_data_in_block_3():
    env = EVERY | COLD | {block3.VAR: '2'}
    assert block3.cost_in('HX_GR', env) == 150
    dm, pm = block3.place('HX_GR', env)
    assert pm == 0x8c462
    lo, hi = block3.room(2)
    taken = []
    for f in block3.on(env):
        d, p = block3.place(f, env)
        n_dm, n_pm = block3.size(f)
        taken.append((d, d + n_dm))
        if f not in block3.b0_place(env):
            taken.append((block3.nw(p), block3.nw(p + n_pm + (n_pm & 1))))
    taken.sort()
    assert lo <= taken[0][0] and taken[-1][1] <= hi
    assert all(b <= c for (_, b), (c, _) in zip(taken, taken[1:]))


def test_the_move_lets_the_gr_meter_sit_beside_three_nam_slots():
    assert block3.slots({'HX_GR': '1'}) == 2
    assert block3.slots({'HX_GR': '1'} | COLD) == 3
    assert block3.slots({'HX_GR': '1', 'HX_CLICK': '1'} | COLD) == 3


def test_the_copy_sits_above_the_features_control_code():
    assert block3.COLD_DDR2 % 2 == 0 and block3.COLD_DDR2 + 336 == block3.CTRL_PM_HI
    assert block3.CTRL_PM_LO + block3.ctrl_used(EVERY) < block3.COLD_DDR2


# ---- patch_coldmove: the image

@pytest.mark.firmware
def test_every_site_is_aimed_at_the_copy():
    _, _, img = moved()
    sm, new = pc.sites(stock()), block3.COLD_DDR2
    assert len(sm) == 245
    for a, t in sm.items():
        assert vd.decode(img.sw, a).text == vd.decode(stock().sw, a).text.replace(f'{t:#x}', f'{new + t - pc.SPAN[0]:#x}')


@pytest.mark.firmware
def test_the_copy_is_in_ddr2_and_nothing_else_changes():
    data, out, img = moved()
    new = block3.COLD_DDR2
    assert [ddr2_isa(img, new + k) for k in range(336)] == pc.copy_words(stock(), new)
    lo, hi = block3.B0
    assert all(img.pm.get(a) == w for a, w in stock().pm.items() if not lo < a < hi - 1)   # the run's ends may stay loaded
    assert not any(a in img.pm for a in range(lo + 1, hi - 1))                                # the rest loads nothing
    sm = pc.sites(stock())
    changed = [a for a, v in stock().sw.items() if img.sw.get(a) != v]
    assert len(changed) == 490 and all(any(s <= a < s + 3 for s in sm) for a in changed)
    assert len(e2(out)) - len(e2(data)) <= 36                              # the copy's block less the cut: the sites in place


@pytest.mark.firmware
def test_a_site_already_changed_is_refused():
    import patch_amp as pa
    data, _ = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])
    _, out, _ = moved()
    with pytest.raises(AssertionError, match='changed before this step'):
        pc.patch_coldmove(out, stock(), log=lambda *a: None)
    assert data != out


@pytest.mark.firmware
def test_write_in_place_refuses_an_address_no_block_loads():
    raw = e2(moved()[0])
    with pytest.raises(SystemExit, match='no stock data block'):
        pc.write_in_place(raw, sw={0x7fffff: 0})


@pytest.mark.firmware
def test_applied_tells_a_moved_image_from_stock():
    data, out, _ = moved()
    assert not pc.applied(e2(data), stock()) and pc.applied(e2(out), stock())


@pytest.mark.firmware
def test_inject_loads_block_0_code_into_a_moved_image():
    import patch_amp as pa
    _, out, _ = moved()
    code = [0x0f7100000001 + k for k in range(289)]
    img = vd.parse_entry2(block3.inject(e2(out), pa.pack_init_l48(0x8c462, code)))
    assert [img.pm[0x8c462 + k] for k in range(289)] == code and img.pm[0x8c462 + 289] == 0     # pack_init_l48's pad NOP


@pytest.mark.firmware
def test_cut_pm_keeps_every_other_word_of_the_block():
    raw = e2(moved()[0])
    img = vd.parse_entry2(pc.cut_pm(raw, 0x8c500, 0x8c510))
    assert not any(a in img.pm for a in range(0x8c501, 0x8c50f))
    assert all(img.pm.get(a) == w for a, w in stock().pm.items() if not 0x8c501 <= a < 0x8c50f)


@pytest.mark.firmware
def test_inject_refuses_block_0_code_without_the_move():
    import patch_amp as pa
    with pytest.raises(SystemExit, match='without the HX_COLD_MOVE move'):
        block3.inject(e2(moved()[0]), pa.pack_init_l48(0x8c462, [0, 0]))
