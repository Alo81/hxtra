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
PLAY_VIEW, EDIT_VIEW, GLOBAL_VIEW = 0, 1, 3     # the firmware's view IDs (docs/research/m4/home-screen.md): Play, Edit, Global Settings
RING, RING_SIZE, QUEUE = 0x28e80000, 0x1000, 0x281f3db0
TICK = 0x28dadb9c                           # the stock tick count, 10 us a tick (docs/research/features/panel-midi.md)
WINDOW = 300_000                            # ticks: the CC 9 = 3 repeat lockout, 3 s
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
        for off, v in ((0, RING), (4, RING_SIZE), (8, 0), (0xc, 0), (0x10, 0), (0x14, 0), (0x18, 0), (0x1c, 0)):
            self.m.u32(QUEUE + off, v)          # the key queue's struct: base, size, read and write offsets, then the totals
        self.tick = 1000
        self.m.stub(TICK, lambda m: m.reg('r0', self.tick))
        self.m.stub(KEY_PUT, self.key_put)
        self.m.stub(KEY_ROOM, lambda m: m.reg('r0', self.room))
        self.m.stub(REQUEST_VIEW, lambda m: self.views.append(('view', m.reg('r0'))))
        self.m.stub(REQUEST_PANEL, lambda m: self.views.append(('panel', m.reg('r0'))))
        self.current_view = PLAY_VIEW

    def queued(self):
        """The events in the emulated ring, as the stock walks it: from the read offset, (write total - read total) / 8 of them."""
        base, size, head = (self.m.u32(QUEUE + o) for o in (0, 4, 8))
        n = (self.m.u32(QUEUE + 0x1c) - self.m.u32(QUEUE + 0x10)) // 8
        return [self.m.read(base + (head + 8 * i) % size, 8) for i in range(n)]

    def preload(self, *events):
        """Events already waiting in the queue, as another producer left them."""
        for e in events:
            self.enqueue(e)

    def enqueue(self, e):
        base, size, tail = (self.m.u32(QUEUE + o) for o in (0, 4, 0xc))
        self.m.write(base + tail, e)
        self.m.u32(QUEUE + 0xc, (tail + 8) % size)
        self.m.u32(QUEUE + 0x1c, self.m.u32(QUEUE + 0x1c) + 8)

    def key_put(self, m):
        """KEY_PUT 0x28db88fc: a class 1 event equal to a queued one is dropped (0x28db89dc..89f4), else it joins the ring."""
        e = m.read(m.reg('r0'), 8)
        self.keys.append(e)
        if not (e[0] == 1 and e in self.queued()):
            self.enqueue(e)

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
    """The Upper Knob's press opens the preset list on the Play view (0); on the Edit view (1) the stock press acts on the selected
    block instead, so there CC 9 = 14 puts nothing (CC 9 = 40 is the plain press)."""
    panel.on = 1
    for view in (GLOBAL_VIEW, EDIT_VIEW):
        panel.current_view = view
        panel.midi(9, 14)
        assert panel.keys == []
    panel.current_view = PLAY_VIEW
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


def test_a_release_still_queued_drops_the_click(panel):
    """The stock drops a put equal to a queued event: a new press and release against a queued release would leave the key pressed."""
    panel.on = 1
    panel.preload(ev(1, 5, 2))
    panel.midi(9, 35)
    assert panel.keys == [] and panel.queued() == [ev(1, 5, 2)]


def test_a_queued_hold_event_drops_the_hold(panel):
    panel.on = 1
    panel.preload(ev(1, 12, 5))
    panel.midi(9, 42)
    assert panel.keys == []


def test_a_queued_event_of_another_key_lets_the_click_in(panel):
    panel.on = 1
    panel.preload(ev(1, 6, 2))
    panel.midi(9, 35)
    assert panel.keys == click(5) and panel.queued() == [ev(1, 6, 2)] + click(5)


def test_an_empty_queue_takes_the_click_and_a_repeat_after_it_is_dropped(panel):
    panel.on = 1
    panel.midi(9, 35)
    assert panel.keys == click(5)
    panel.midi(9, 35)
    assert panel.keys == click(5), 'the press and release are still queued'


def test_a_queued_turn_does_not_block_a_turn(panel):
    panel.on = 1
    panel.preload(ev(2, 3, 1))
    panel.midi(41, 65)
    assert panel.keys == [ev(2, 3, 1)]


def test_a_turn_needs_room_for_one_event_and_the_spare(panel):
    panel.on = 1
    panel.room = 64 + 7
    panel.midi(41, 65)
    assert panel.keys == []
    panel.room = 64 + 8
    panel.midi(41, 65)
    assert panel.keys == [ev(2, 3, 1)]


def test_the_chord_needs_room_for_four_events(panel):
    panel.on = 1
    panel.room = 64 + 31
    panel.midi(9, 3)
    assert panel.keys == []
    panel.room = 64 + 32
    panel.midi(9, 3)
    assert len(panel.keys) == 4


def test_a_queued_release_past_the_end_of_the_ring_is_found(panel):
    """The scan wraps at the size, as 0x28db9ae0 does: events in the last slot and the first, read offset at size - 8."""
    panel.on = 1
    panel.m.u32(QUEUE + 8, RING_SIZE - 8)
    panel.m.u32(QUEUE + 0xc, RING_SIZE - 8)
    panel.preload(ev(1, 6, 2), ev(1, 5, 2))
    assert panel.queued() == [ev(1, 6, 2), ev(1, 5, 2)]
    panel.midi(9, 35)
    assert panel.keys == []


def test_a_read_total_ahead_of_the_write_total_does_not_loop_the_ring(panel):
    """A put and its consumption between the two loads: the count wraps below zero; clamped to the ring's slots, the group is decided."""
    panel.on = 1
    panel.m.u32(QUEUE + 0x10, 0x100)
    panel.midi(9, 35)
    assert panel.keys == click(5)


def test_cc9_3_does_nothing_on_the_save_screen(panel):
    """The stock key listener 0x28d95b94 treats VIEW + ACTION on view 4 (Save Preset) as the quick save, so a second CC 9 = 3 there
    would write the preset: it is taken and puts nothing. On other views it is the chord that opens the Save screen."""
    panel.on = 1
    panel.current_view = 4
    panel.midi(9, 3)
    assert panel.keys == []
    panel.current_view = EDIT_VIEW
    panel.midi(9, 3)
    assert len(panel.keys) == 4


CHORD = [ev(1, 5, 1), ev(1, 6, 1), ev(1, 5, 2), ev(1, 6, 2)]


def drain(panel):
    """The UI drained the queue: what was put stays in panel.keys, the ring is empty again."""
    panel.m.u32(QUEUE + 0x10, panel.m.u32(QUEUE + 0x1c))
    panel.m.u32(QUEUE + 8, panel.m.u32(QUEUE + 0xc))


def test_a_second_cc9_3_within_the_window_queues_nothing(panel):
    """The view-4 guard reads the view when the CC arrives, but the stock listener checks it when the chord is delivered: two CCs
    before the UI switched would still quick-save. The second is ignored for about 3 s on the stock tick."""
    panel.on = 1
    panel.current_view = EDIT_VIEW
    panel.midi(9, 3)
    assert panel.keys == CHORD
    drain(panel)
    for dt in (1, 50_000, WINDOW - 1):
        panel.tick = 1000 + dt
        panel.midi(9, 3)
        assert panel.keys == CHORD, f'ignored {dt} ticks after the first'


def test_a_cc9_3_after_the_window_queues_the_chord_again(panel):
    panel.on = 1
    panel.current_view = EDIT_VIEW
    panel.midi(9, 3)
    drain(panel)
    panel.tick = 1000 + WINDOW
    panel.midi(9, 3)
    assert panel.keys == CHORD * 2
    drain(panel)
    panel.tick += 10                             # the window restarts at the second send
    panel.midi(9, 3)
    assert panel.keys == CHORD * 2


def test_the_cc9_3_lockout_survives_the_tick_wrapping(panel):
    panel.on = 1
    panel.current_view = EDIT_VIEW
    panel.tick = 0xffffff00
    panel.midi(9, 3)
    drain(panel)
    panel.tick = 0x1000                          # wrapped, 0x1100 ticks later
    panel.midi(9, 3)
    assert panel.keys == CHORD
    panel.tick = (0xffffff00 + WINDOW) & 0xffffffff
    panel.midi(9, 3)
    assert panel.keys == CHORD * 2


def test_the_first_cc9_3_is_not_held_back_by_an_early_tick(panel):
    """The unit's tick starts at 0 at boot: a CC 9 = 3 in its first second must still go."""
    panel.on = 1
    panel.current_view = EDIT_VIEW
    panel.tick = 5
    panel.midi(9, 3)
    assert panel.keys == CHORD


def test_the_lockout_is_only_for_cc9_3(panel):
    panel.on = 1
    panel.current_view = EDIT_VIEW
    panel.midi(9, 3)
    drain(panel)
    panel.midi(9, 35)
    assert panel.keys[-2:] == click(5)


def test_cc9_39_does_nothing_on_the_save_screen(panel):
    """Knob 3's press is the Save screen's Save button (0x28dcaddc, key code 2 at the Save kind): never by MIDI there. Elsewhere
    it is the plain press, and the other knob presses are untouched on view 4."""
    panel.on = 1
    panel.current_view = 4
    panel.midi(9, 39)
    assert panel.keys == []
    for value, code in ((37, 0), (38, 1), (40, 3), (41, 4)):
        panel.midi(9, value)
        assert panel.keys[-2:] == click(code)
    del panel.keys[:]
    panel.current_view = EDIT_VIEW
    panel.midi(9, 39)
    assert panel.keys == click(2)
