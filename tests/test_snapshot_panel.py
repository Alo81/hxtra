"""Today's code on the snapshots Panel MIDI starts from (docs/research/features/panel-midi.md, build plan): the Edit view (firmware view 1,
the signal flow; CC 9's key events act there) and Global Settings > MIDI/Tempo (the Base Channel), each a control event put through the stock UI event
post as the key queue's drain puts a real one, and the screen read back. The snapshots (tools/unit/capture.py) hold Line 6's code
and data and stay local; the tests skip without them. A snapshot folder's unit_page_right.png is the unit's screenshot of the
same press on the same build (2026-12-01), compared where it is there."""
import os
import struct

import numpy as np
import pytest

import snapemu

POST, REQUESTS = 0x28db8830, 0x28d93db4        # the UI event post (every listener, m4/footswitches.md); the UI task's requests
SETTING_GET, SETTING_TURN = 0x28e1ef64, 0x28e20158      # (id, &{type, value}); (id, clicks, 1): Global Settings' knob turn
GS, PAGE = 0x2812957c, 0x28dce854              # the Global Settings view (+0xa section, +0xb page); its page paint
MIDI_TEMPO_IDS = 0x28e3b570                    # section 4's setting IDs, 3 a page
CURRENT_VIEW = 0x28128260
EDIT, GLOBAL_SETTINGS = 1, 3                   # the firmware's view IDs (docs/research/m4/home-screen.md); 0 is Play
PRESS, RELEASE = 1, 2
PAGE_RIGHT, KNOB1, KNOB4 = 8, 0, 3


def post(s, cls, code, value):
    s.call(POST, s.scratch(struct.pack('<BBBBi', cls, code, 0, 0, value)), steps=20_000_000)


def press(s, code):
    post(s, 1, code, PRESS)
    post(s, 1, code, RELEASE)
    s.call(REQUESTS, steps=20_000_000)


def changed(a, b):
    """(rows, columns) spanned by the pixels that differ, or None."""
    d = np.argwhere((a != b).any(-1))
    return (range(d[:, 0].min(), d[:, 0].max() + 1), range(d[:, 1].min(), d[:, 1].max() + 1)) if len(d) else None


def like_unit(s, screen, rows=slice(None)):
    path = os.path.join(s.path, 'unit_page_right.png')
    if not os.path.exists(path):
        return
    from PIL import Image
    unit = np.array(Image.open(path).convert('RGB'))
    assert (np.abs(unit[rows].astype(int) - screen[rows].astype(int)).max(-1) > 8).sum() == 0, 'the unit showed another screen'


@pytest.mark.parametrize('name, title', [('home_preset78', 'Input'), ('home_loop_gate_comp', 'FX Loop')])
def test_page_right_on_the_edit_view_shows_the_selected_blocks_next_knob_page(snapshot, name, title):
    """PAGE> pressed and released: the bottom half (the selected block's knobs) repainted with its second page, the chain
    above it left as it was. As the unit drew it, pixel for pixel; home_preset78 below its title row, whose edited marker the
    unit showed after a preset restore."""
    s = snapshot(name)
    assert s.u8(CURRENT_VIEW) == EDIT and not s.merged['lost']
    before = snapemu.screen(s)
    press(s, PAGE_RIGHT)
    after = snapemu.screen(s)
    rows, _ = changed(before, after)
    assert rows.start >= 120, 'only the knob area'
    like_unit(s, after, slice(20, None) if name == 'home_preset78' else slice(None))


def test_knob4_on_midi_tempo_steps_to_displays(snapshot):
    s = snapshot('gs_midi_tempo')
    assert s.u8(CURRENT_VIEW) == GLOBAL_SETTINGS and (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (4, 0)
    before = snapemu.screen(s)
    post(s, 2, KNOB4, 1)
    s.call(REQUESTS, steps=20_000_000)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (5, 0), 'Displays'
    rows, _ = changed(before, snapemu.screen(s))
    assert rows.start < 60 < 200 < rows.stop, 'the icon row and the section repainted'


def test_knob1_on_midi_tempo_sets_the_base_channel_four_counts_a_step(snapshot):
    """The turn reaches the setter (SETTING_TURN, through Global Settings' turn handler 0x28dcef50), which takes a step every
    4 counts (its count 0x2823b920). The value is 0-based (the screen's channel 1 is 0) and kept at 0x2845eea8 + 0x28 * id.
    The page does not repaint by itself here: on the unit something after the setter does (not found); the test paints it."""
    s = snapshot('gs_midi_tempo')
    base = s.u16(MIDI_TEMPO_IDS)
    assert base == 9, 'MIDI Base Channel, Knob 1 on page 1'

    def value():
        b = s.scratch(bytes(8))
        assert s.call(SETTING_GET, base, b) == 0
        return struct.unpack('<BxxxI', s.read(b, 8))
    assert value() == (2, 0) and s.u32(0x2845eea8 + 0x28 * base) == 0
    before = snapemu.screen(s)
    post(s, 2, KNOB1, 3)
    assert value() == (2, 0), 'three counts: not yet a step'
    post(s, 2, KNOB1, 1)
    assert value() == (2, 1) and s.u32(0x2845eea8 + 0x28 * base) == 1
    s.call(PAGE, GS, steps=20_000_000)
    rows, cols = changed(before, snapemu.screen(s))
    assert cols.stop <= 107 and 150 < rows.start and rows.stop <= 190, "only Knob 1's value and its bar: channel 2"
