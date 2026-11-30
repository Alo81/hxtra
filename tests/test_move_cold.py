"""tools/sharc/move_cold.py: DDR2 round 5's trial move of a stock 48-bit run to DDR2 (a test image only)."""
import functools
import os
import sys

import pytest

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', d) for d in ('', 'sharc')]
import move_cold as mc  # noqa: E402
import visa_dis as vd  # noqa: E402


@functools.lru_cache(maxsize=1)
def img():
    if not os.environ.get("HX_STOMP_HXF"):
        pytest.skip("HX_STOMP_HXF is not set")
    return vd.load()


@pytest.mark.firmware
def test_every_reference_is_a_call_site_in_ddr2_control_code():
    sm = mc.sites(img())
    assert len(sm) == 245 and all(a >= vd.DDR_VISA for a in sm)
    assert mc.entries(sm) == [0x8c46b, 0x8c46c, 0x8c4d1, 0x8c51b, 0x8c59e]   # round 4's never-called entries in the run


@pytest.mark.firmware
def test_the_copy_reads_as_the_run_moved():
    words = mc.copy_words(img(), 0x21a95a)           # asserts each instruction's text, addresses inside the run moved
    patched = [a for k, a in enumerate(range(mc.SPAN[0], mc.SPAN[1] + 1)) if words[k] != img().pm[a]]
    assert patched == [0x8c52e, 0x8c530]             # the absolute JUMPs inside it; PC-relative ones and RTS move as they are


@pytest.mark.firmware
def test_move_blocks_reaim_every_site_and_trap_the_old_run():
    syms = {'MS_NEW': 0x21a95a, 'ms_trap': 0x219000, **{f'MS_C{k}': 0x219100 + 2 * k for k in range(5)}}
    ldr = mc.move_blocks(mc.asm(img()), syms)        # asserts each re-aimed site's text
    i, tags = 0, []
    while i < len(ldr):
        tag, cnt, addr = ldr[i:i + 3]
        tags.append((tag, cnt, addr))
        i += 3 + vd._WORDS[tag](cnt)
    assert tags[1] == (5, 336, mc.SPAN[0]) and all(t == 10 for t, _, _ in tags[2:])
    start = 3 + vd._WORDS[tags[0][0]](tags[0][1]) + 3          # the tag-5 block's body: 48-bit words, little-endian
    body = b''.join(x.to_bytes(4, 'little') for x in ldr[start:start + vd._WORDS[5](336)])
    old = {int.from_bytes(body[6 * k:6 * k + 6], 'little') for k in range(336)}
    assert [vd.isa_text(w, mc.SPAN[0]) for w in old] == ['CALL 0x219000']   # every old address: CALL ms_trap
