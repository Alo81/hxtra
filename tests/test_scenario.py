"""tools/unit/scenario.py's step lists: macros expand, comments and blank steps drop, an unknown macro stops it."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'unit'))
import scenario  # noqa: E402


def test_steps_split_on_semicolons_and_lines_and_drop_comments():
    assert scenario.expand('press view; # a note\n\nshot a b ; turn knob1 -2') == ['press view', 'shot a b', 'turn knob1 -2']


def test_macros_expand_inside_macros():
    steps = scenario.expand('@mixer2')
    assert steps[:3] == scenario.expand(scenario.MACROS['gs']) and steps[-2:] == ['turn knob4 -1', 'press page_right']


def test_an_unknown_macro_stops_the_run():
    with pytest.raises(SystemExit, match='no macro @nope'):
        scenario.expand('@nope')
