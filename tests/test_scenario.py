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


def test_a_first_boot_or_up_opens_the_session_itself():
    assert scenario.connects_itself(['up', 'press view']) and scenario.connects_itself(['boot x.hxf ram'])
    assert not scenario.connects_itself(['press view', 'up']) and not scenario.connects_itself([])


class FakeUnit:
    def __init__(self):
        self.opened, self.closed = 0, 0

    def connect(self, timeout=240):
        self.opened += 1
        return 2.0

    def close(self):
        self.closed += 1


def test_up_connects_once_and_reports_it():
    unit, notes = FakeUnit(), []
    scenario.run(unit, ['up', 'wait 0'], '.', [], log=notes.append)
    assert unit.opened == 1 and notes == ['up: up after 2 s']


def test_an_unknown_step_stops_the_run():
    with pytest.raises(SystemExit, match="unknown step 'jump'"):
        scenario.run(FakeUnit(), ['jump'], '.', [])
