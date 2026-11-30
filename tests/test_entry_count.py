"""entry_count (a test image's hit counters, fork #6 round 4): the stub generator on stock code, and the reader."""
import functools
import os
import re

import pytest

import entry_count as ec
import visa_dis as v


@functools.lru_cache(maxsize=1)
def stock():
    path = os.environ.get("HX_STOMP_HXF")
    if not path:
        pytest.skip("HX_STOMP_HXF is not set")
    return v.load(path)


def test_read_decodes_the_three_masks():
    nums = [7, 0b101, 0, 0, 0b100, 0, 0, 0b1, 0, 0]
    win, got = ec.read(nums, (0x10, 0x20, 0x30))
    assert win == 7 and got == {0x10: (True, False, True), 0x20: (False, False, False), 0x30: (True, True, False)}


@pytest.mark.firmware
def test_every_entry_plans_and_moves_at_most_two_instructions():
    img = stock()
    for e in ec.ENTRIES:
        moved, n = ec.plan(img, e)
        assert moved is not None, (hex(e), n)
        assert 1 <= len(moved) <= 2 and (n == 1 if e < 0x100000 else n >= 3)


@pytest.mark.firmware
def test_stubs_are_four_instructions_ending_in_the_jump_back():
    text = ec.asm(stock())
    ddr2 = text.split("//@@DDR2\n")[1]
    stubs = re.split(r"^EC_S\d+:.*\n", ddr2, flags=re.M)[1:]
    assert len(stubs) == len(ec.ENTRIES)
    for e, body in zip(ec.ENTRIES, stubs):
        lines = [x.strip() for x in body.strip().splitlines()]
        n = ec.plan(stock(), e)[1]
        assert len(lines) == 4 and lines[0] == "CALL ec_hit;" and lines[-1] == f"JUMP {e + n:#x};", (hex(e), lines)


@pytest.mark.firmware
def test_a_delayed_branch_first_is_refused():
    assert ec.plan(stock(), 0x17404a)[0] is None            # CJUMP 0x1762ee (DB)
