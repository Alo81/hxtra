"""Panel MIDI (src/m4/panel_midi.s, called first by um_midi in src/m4/usb_monitor.s): the CCs that go through the stock functions,
in unicorn. The stock GLOBAL_CC, KEY_PUT, KEY_ROOM, REQUEST_VIEW and REQUEST_PANEL are stubs that record their calls."""
import struct

import pytest

import features
import setting_ids
from features import usb_monitor as um
from test_usb_monitor import (APP, CONTROLLERS_CC, CTX, LEVEL_IDS, MAIN, STORE, VIRT, LearnMonitor, _code)

MODS = features.load()
IDS = setting_ids.by_name()
PANEL_ID = IDS['mixer_page.panel_midi']
PM_MOD = 0x28ea0000                         # panel_midi.s, next to the usb_monitor.s module at MOD
GLOBAL_CC, KEY_PUT, KEY_ROOM = 0x28d9b120, 0x28db88fc, 0x28db9a58
REQUEST_VIEW, REQUEST_PANEL, CURRENT_VIEW = 0x28d96320, 0x28d9638c, 0x28128260
_pm = {}


class PanelMonitor(LearnMonitor):
    """LearnMonitor built with Panel MIDI: panel.on is the setting's value (None: unset, Off); panel.globals, .keys and .views
    record the stock calls, panel.room is what KEY_ROOM answers and panel.current_view the byte at CURRENT_VIEW."""

    def __init__(self, m4emu):
        if 'code' not in _pm:
            _pm['code'], sym = m4emu.assemble('src/m4/panel_midi.s', MODS, IDS)
            _pm['pm_cc'] = PM_MOD + sym['pm_cc']
        saved = _code.get('learn')
        _code['learn'] = m4emu.assemble('src/m4/usb_monitor.s', MODS, IDS, virt_set=0x28e90000,
                                        inc={'io_mix.inc': um.io_mix_inc(True, STORE, VIRT, _pm['pm_cc'])})
        try:
            super().__init__(m4emu)
        finally:
            if saved is None:
                del _code['learn']
            else:
                _code['learn'] = saved
        self.on = None
        self.globals, self.keys, self.views, self.room = [], [], [], 8000
        self.m.load(PM_MOD, _pm['code'])
        self.m.stub(GLOBAL_CC, lambda m: self.globals.append((m.reg('r0'), m.reg('r1'))))
        self.m.stub(KEY_PUT, lambda m: self.keys.append(m.read(m.reg('r0'), 8)))
        self.m.stub(KEY_ROOM, lambda m: m.reg('r0', self.room))
        self.m.stub(REQUEST_VIEW, lambda m: self.views.append(('view', m.reg('r0'))))
        self.m.stub(REQUEST_PANEL, lambda m: self.views.append(('panel', m.reg('r0'))))
        self.current_view = 1

    @property
    def current_view(self):
        return self.m.read(CURRENT_VIEW, 1)[0]

    @current_view.setter
    def current_view(self, n):
        self.m.u8(CURRENT_VIEW, n)

    def get_value(self, m):
        if m.reg('r0') != PANEL_ID:
            return super().get_value(m)
        if self.on is None:
            m.reg('r0', -1)
        else:
            m.write(m.reg('r1'), (2).to_bytes(4, 'little') + self.on.to_bytes(4, 'little'))
            m.reg('r0', 0)


@pytest.fixture
def panel(m4emu):
    return PanelMonitor(m4emu)


def test_off_passes_every_panel_cc_on_unchanged(panel):
    for cc in (9, 37, 38, 41, 42):
        panel.midi(cc, 100)
        assert tuple(panel.m.calls(CONTROLLERS_CC)[-1])[2] == cc
    assert panel.globals == [] and panel.keys == [] and panel.views == []


@pytest.mark.parametrize('cc, value, call', [(38, 0, (75, 0)), (39, 64, (76, 64)), (40, 127, (77, 127)),
                                             (37, 0, (71, 0)), (37, 3, (71, 3)),
                                             (9, 12, (72, 0)), (9, 13, (72, 127)), (9, 34, (68, 127))])
def test_stock_switch_ccs(panel, cc, value, call):
    panel.on = 1
    stock = len(panel.m.calls(CONTROLLERS_CC))
    panel.midi(cc, value)
    assert panel.globals == [call] and len(panel.m.calls(CONTROLLERS_CC)) == stock


def test_cc37_past_3_and_unused_cc9_values_are_taken_and_do_nothing(panel):
    panel.on = 1
    for cc, v in ((37, 4), (37, 127), (9, 1), (9, 2), (9, 33), (9, 52), (9, 127)):
        panel.midi(cc, v)
    assert panel.globals == [] and panel.keys == [] and panel.m.calls(CONTROLLERS_CC) == []


def test_cc9_0_asks_for_the_play_view(panel):
    panel.on = 1
    panel.midi(9, 0)
    assert panel.views == [('view', 0), ('panel', 1)]


def test_other_ccs_still_reach_learn_and_the_window(panel):
    panel.on, panel.mix, panel.cc = 1, 1, 1
    panel.send(CTX, APP, 0, MAIN)
    panel.midi(82, 127)
    assert panel.stored[-1] == (LEVEL_IDS[0], 73)


def test_ccs_outside_the_map_go_on_with_panel_midi_on(panel):
    panel.on = 1
    for cc in (8, 10, 36, 43, 60):
        panel.midi(cc, 5)
        assert tuple(panel.m.calls(CONTROLLERS_CC)[-1])[2] == cc
    assert panel.globals == []


def test_the_build_names_panel_midi_with_learn_only():
    assert '.equ PANEL, 1\n.equ PM_CC, 0x28e60041\n' in um.io_mix_inc(True, STORE, VIRT, 0x28e60040)
    assert '.equ PANEL, 0\n' in um.io_mix_inc(True, STORE, VIRT) and '.equ PANEL, 0\n' in um.io_mix_inc(True, None, None, 0x40)


def ev(cls, code, value):
    return bytes([cls, code, 0, 0]) + struct.pack('<i', value)


def click(code):
    return [ev(1, code, 1), ev(1, code, 2)]


@pytest.mark.parametrize('value, events', [
    (5, click(7)), (6, click(8)), (35, click(5)), (36, click(6)),
    (37, click(0)), (38, click(1)), (39, click(2)), (40, click(3)), (41, click(4)),
    (3, [ev(1, 5, 1), ev(1, 6, 1), ev(1, 5, 2), ev(1, 6, 2)]),
    *[(42 + n, [ev(1, 12 + n, 1), ev(1, 12 + n, 5), ev(1, 12 + n, 2)]) for n in range(5)],
    *[(47 + n, [ev(1, 32 + n, 1)]) for n in range(5)]])
def test_cc9_key_events(panel, value, events):
    panel.on = 1
    panel.midi(9, value)
    assert panel.keys == events


@pytest.mark.parametrize('cc, value, events', [(41, 65, [ev(2, 3, 1)]), (41, 127, [ev(2, 3, 63)]), (41, 63, [ev(2, 3, -1)]),
                                               (41, 0, [ev(2, 3, -64)]), (42, 70, [ev(2, 4, 6)]), (41, 64, []), (42, 64, [])])
def test_upper_and_lower_knob_relative_turns(panel, cc, value, events):
    panel.on = 1
    panel.midi(cc, value)
    assert panel.keys == events
    assert panel.m.calls(CONTROLLERS_CC) == [], 'taken, even at 64'


def test_preset_list_only_on_the_play_view(panel):
    panel.on = 1
    panel.current_view = 3            # Global Settings
    panel.midi(9, 14)
    assert panel.keys == []
    panel.current_view = 1            # Play
    panel.midi(9, 14)
    assert panel.keys == click(3)


def test_a_full_queue_drops_the_group_and_never_puts(panel):
    panel.on = 1
    panel.room = 64 + 8 * 3 - 1        # one byte short of a hold's three events
    panel.midi(9, 42)
    assert panel.keys == []
    panel.room = 64 + 8 * 3
    panel.midi(9, 42)
    assert len(panel.keys) == 3


def test_a_click_puts_press_and_release_together_or_nothing(panel):
    panel.on = 1
    panel.room = 64 + 8                # room for one event, not two
    panel.midi(9, 35)
    assert panel.keys == [], 'never a press without its release'
