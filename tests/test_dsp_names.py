"""tools/ghidra-scripts/dsp_names.py: the SHARC function names from the model and registry tables (no Ghidra needed)."""
import functools
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools' / 'ghidra-scripts'))
import dsp_names  # noqa: E402


def test_isa_addresses_are_named_at_their_short_word_alias():
    assert dsp_names.sw(0x8ea4f) == 3 * 0x8ea4f - 0x80000      # reset
    assert dsp_names.sw(0x611ddd) == 0x611ddd                  # already short-word (DDR2 VISA)


@pytest.mark.parametrize('names,fam', [
    (['L6SPB_PolyWham', 'L6SPB_PolyPitch'], 'Poly'),
    (['HD2_ReverbPlateMono', 'HD2_ReverbPlateStereo'], 'ReverbPlate'),
    (['HD2_DistMegaphone', 'VIC_PitchTwelveStringMono'], None),
    (['L6SPB_Mix'], None),                                    # too short to say anything
])
def test_family_is_the_models_shared_prefix(names, fam):
    assert dsp_names.family(names) == fam


@functools.lru_cache(maxsize=None)
def table():
    path = os.environ.get('HX_STOMP_HXF')
    if not path:
        pytest.skip('HX_STOMP_HXF is not set')
    return dsp_names.names(path)


@pytest.mark.firmware
def test_stock_table_names_every_registry_function():
    t = table()
    assert len(t) > 600
    assert t[dsp_names.sw(dsp_names.RESET)][0] == 'reset'
    assert len({n for n, _ in t.values()}) == len(t)          # no two functions share a name


@pytest.mark.firmware
def test_stock_names_say_which_models_use_a_primitive():
    t = table()
    name, comment = t[0x6161b7]                                # primitive 0x9c4e's init: the Poly pitch models
    assert name == 'prim_9c4e_init'
    assert 'L6SPB_PolyWham' in comment and 'L6SPB_PolyPitch' in comment
    assert t[0x1729d5][0] == 'poly_engine_1729d5'              # research's names win
