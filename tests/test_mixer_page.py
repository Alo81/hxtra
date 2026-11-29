"""tools/features/mixer_page.py and src/m4/mixer_page.s: the Mixer section's drawn pages in unicorn (a turn or press on one is the
mixer's, stored and told to the view, and taken from the stock handler; anything else is left to it; the paint draws the page over
the screen while Global Settings shows it; leaving a drawn page brings the stock screen back), and the firmware it builds."""
import struct

import pytest

import features
import setting_ids
from features import mixer_page as mp
from features import output_mixer as om
from features import input_mixer as im
from firmware import built

MODS = features.load()
IDS = setting_ids.by_name()
MOD = 0x28e60000
VSET = 0x28e90000
GET_VALUE = 0x28e1f844
CAT = 9                                     # any category number: the test's view says it
CHANGED, REDRAW, CLEAR, IS_CURRENT = 0x28dceb30, 0x28db8508, 0x28db8554, 0x28d96134
TEXT_INVAL, IMAGE_INVAL, FILL, TEXT = 0x28e24be0, 0x28e24c80, 0x100017e8, 0x28db7aa4
VIEW, TOP, EVENT = 0x28a00000, 0x28a01000, 0x28a02000
FB = 0x28d1ce98
SETTINGS = {f'{features.name(m)}.{s.key}': s for m in (om, im) for s in m.SETTINGS}
PAGES = mp.pages()
_code = {}


class Page:
    """mixer_page.s with GET_VALUE answering self.values (by ID; absent: unset), the engine's store into it, and the UI logged."""

    def __init__(self, m4emu):
        if 'mp' not in _code:
            _code['mp'] = m4emu.assemble('src/m4/mixer_page.s', MODS, IDS, virt_set=VSET,
                                         inc={'mixer_page.inc': mp.inc(CAT, SETTINGS, IDS)})
        code, self.sym = _code['mp']
        self.m = m4emu.M4(code, MOD)
        self.values, self.stored, self.texts, self.fills = {}, [], [], []
        self.current = 1
        self.m.stub(GET_VALUE, self.get_value)
        self.m.stub(VSET, self.vset)
        self.m.stub(IS_CURRENT, lambda m: m.reg('r0', self.current if m.reg('r0') == 3 else 0))
        self.m.stub(TEXT, self.text)
        self.m.stub(FILL, self.fill)
        for fn in (CHANGED, REDRAW, CLEAR, TEXT_INVAL, IMAGE_INVAL):
            self.m.stub(fn)
        self.m.write(VIEW, bytes(0x50))
        self.show(CAT, 1)

    def show(self, section, page, mode=0):
        self.m.write(VIEW + 0xa, bytes([section, page]))
        self.m.write(VIEW + 0x44, bytes([mode]))

    def get_value(self, m):
        pid = m.reg('r0')
        if pid not in self.values:
            m.reg('r0', -1)
        else:
            m.write(m.reg('r1'), struct.pack('<II', 2, self.values[pid]))
            m.reg('r0', 0)

    def vset(self, m):
        self.stored.append((m.reg('r0'), m.reg('r1')))
        self.values[m.reg('r0')] = m.reg('r1')
        m.reg('r0', 0)

    def text(self, m):
        raw = m.read(m.reg('r1'), 32)
        y, font, colour, anchor, mode = m.stack_args(5)
        assert m.reg('r0') == FB and mode == 1 and m.reg('r2') > 1
        self.texts.append((raw[:raw.index(0)].decode(), m.reg('r3'), y, font, colour, anchor))

    def fill(self, m):
        h, colour, anchor = m.stack_args(3)
        assert m.reg('r0') == FB and anchor == 0
        self.fills.append((m.reg('r1'), m.reg('r2'), m.reg('r3'), h, colour))

    def event(self, code, arg):
        self.m.write(EVENT, bytes([0, code, 0, 0]) + struct.pack('<i', arg))

    def handle(self, sym, code, arg):
        """The chain around a stock handler: before, (the stock, which sees) the event's code, after -> that code."""
        self.event(code, arg)
        self.m.call(MOD + self.sym[sym], EVENT, VIEW)
        seen = self.m.read(EVENT + 1, 1)[0]
        self.m.call(MOD + self.sym['mp_done'], EVENT, VIEW)
        assert self.m.read(EVENT + 1, 1)[0] == code, 'the code back as it came'
        return seen

    def turn(self, knob, delta):
        return self.handle('mp_turn', knob, delta)

    def press(self, code, kind=1):
        return self.handle('mp_key', code, kind)

    def told(self):
        return [tuple(c[:2]) for c in self.m.calls(CHANGED)]


@pytest.fixture
def page(m4emu):
    return Page(m4emu)


def ident(page_no, col):
    return IDS[PAGES[page_no][1][col][0]]


KNOB_COLUMN = {0: 0, 1: 1, 2: 2, 4: 3, 3: 4}    # Knobs 1..3, the Lower Knob (code 4) the fourth source, the Upper (3) the level


@pytest.mark.parametrize('knob', sorted(KNOB_COLUMN))
def test_a_turn_on_a_drawn_page_steps_its_level_four_counts_a_step(page, knob):
    pid = ident(0, KNOB_COLUMN[knob])
    page.values[pid] = 30
    assert page.turn(knob, 3) == 9 and page.stored == [], 'taken from the stock handler; under a step'
    assert page.turn(knob, 1) == 9 and page.stored == [(pid, 31)]
    assert page.told() == [(VIEW, pid)] and tuple(page.m.calls(REDRAW)[-1][:2]) == (0, 1)
    page.turn(knob, -8)
    assert page.stored[-1] == (pid, 29)


def test_a_turn_clamps_and_stores_nothing_unchanged(page):
    pid = ident(2, 0)                       # Send L, A Left
    page.show(CAT, 3)
    page.values[pid] = 72
    page.turn(0, 40)
    assert page.stored == [(pid, 73)]
    page.turn(0, 4)
    assert page.stored == [(pid, 73)], 'at +12 dB already'
    page.turn(0, -400)
    assert page.stored[-1] == (pid, 0)


def test_each_column_keeps_its_own_counts_and_a_new_page_drops_them(page):
    page.turn(0, 2)
    page.turn(1, 2)
    assert page.stored == []
    page.m.call(MOD + page.sym['mp_section'], VIEW)
    page.show(CAT, 2)
    page.m.call(MOD + page.sym['mp_section'], VIEW)
    page.turn(0, 2)
    assert page.stored == [], 'the 2 counts on page 1 were dropped'
    page.turn(0, 2)
    assert page.stored == [(ident(1, 0), SETTINGS[PAGES[1][1][0][0]].default + 1)]


@pytest.mark.parametrize('section, pg, mode', [(CAT, 0, 0), (CAT - 1, 1, 0), (CAT, 1, 1), (CAT, 1 + len(PAGES), 0)])
def test_off_a_drawn_page_the_stock_handlers_have_it_all(page, section, pg, mode):
    page.show(section, pg, mode)
    for knob in range(5):
        assert page.turn(knob, 8) == knob
        assert page.press(knob) == knob
    assert page.stored == [] and page.told() == []


def test_the_other_keys_and_the_releases_stay_stock(page):
    for code in (5, 6, 7, 8):
        assert page.press(code) == code
    for code in range(5):
        assert page.press(code, kind=2) == code
    assert page.turn(5, 4) == 5
    assert page.stored == []


def test_a_press_sets_the_default_and_at_the_default_toggles(page):
    a_left, level = ident(0, 0), ident(0, 4)
    assert page.press(0) == 3
    assert page.stored == [(a_left, 0)], 'Main L, A Left: 0 dB -> Off'
    page.press(0)
    assert page.stored[-1] == (a_left, om.STEP_0DB)
    page.values[a_left] = 30
    page.press(0)
    assert page.stored[-1] == (a_left, om.STEP_0DB), 'elsewhere: the default'
    page.press(3)                           # the Upper Knob's press: the output's level
    assert page.stored[-1] == (level, 0) and page.told()[-1] == (VIEW, level)
    a_right = ident(0, 1)
    page.press(4)                           # the Lower Knob's: B Right; Main L's A Right is Off by default
    assert page.stored[-1] == (ident(0, 3), om.STEP_0DB)
    page.press(1)
    assert page.stored[-1] == (a_right, om.STEP_0DB)


def test_on_an_input_page_the_upper_knob_is_nobodys(page):
    page.show(CAT, 1 + 6)                   # In Block L
    assert page.turn(3, 8) == 9 and page.press(3) == 3
    assert page.stored == []
    page.turn(0, 4)
    assert page.stored == [(IDS['input_mixer.l_main_l'], om.STEP_0DB + 1)]


def paint(page, sym='mp_draw'):
    page.texts.clear()
    page.fills.clear()
    page.m.call(MOD + page.sym[sym], FB, TOP if sym == 'mp_draw_top' else FB)


def test_the_paint_draws_the_page_over_the_whole_screen(page):
    page.values = {ident(0, 0): 73, ident(0, 1): 0, ident(0, 2): om.STEP_0DB, ident(0, 3): 1, ident(0, 4): 0}
    page.turn(0, 0)                         # the view, noted
    paint(page)
    assert page.fills[0] == (0, 0, 320, 240, 0), 'black first'
    words = [t[0] for t in page.texts]
    assert words == ['Mixer: Main L', 'A Left', '+12 dB', 'A Right', 'Off', 'B Left', '0 dB', 'B Right', '-60 dB', 'Level', 'Off']
    title = page.texts[0]
    assert title[1:] == (160, 238, 1, mp.WHITE, 7)
    bars = page.fills[1:]
    assert bars[0] == (8, 40, 64, 10, mp.DIM) and bars[1] == (8, 40, 64, 10, mp.BAR), 'A Left full'
    assert (88, 40, 64, 10, mp.DIM) in bars and not any(b[0] == 88 and b[4] == mp.BAR for b in bars), 'Off: no lit part'
    assert (168, 40, 64 * om.STEP_0DB // 73, 10, mp.BAR) in bars


def test_the_top_views_paint_draws_it_too_and_notes_the_view(page):
    page.m.call(MOD + page.sym['mp_section'], VIEW)     # a drawn page shown
    paint(page, 'mp_draw_top')
    assert page.texts and page.fills[0] == (0, 0, 320, 240, 0)
    page.show(CAT, 0)
    page.m.call(MOD + page.sym['mp_section'], VIEW)     # leaving: the top view's widgets drawn again
    assert [c[0] for c in page.m.calls(TEXT_INVAL)] == [TOP + 8, TOP + 0x60, TOP + 0x90]
    assert [c[0] for c in page.m.calls(IMAGE_INVAL)] == [TOP + 0x110 + 0x24 * k for k in range(6)]
    assert len(page.m.calls(CLEAR)) == 1 and tuple(page.m.calls(REDRAW)[-1][:2]) == (1, 1)


@pytest.mark.parametrize('db', [-60, -9, -1, 1, 10, 12])
def test_a_values_text_is_its_db(page, db):
    page.values[ident(0, 0)] = om.STEP_0DB + db
    page.turn(0, 0)
    paint(page)
    assert page.texts[2][0] == f'{db:+d} dB'


def test_nothing_is_drawn_off_a_drawn_page_or_outside_global_settings(page):
    page.turn(0, 0)
    page.current = 0
    paint(page)
    assert page.texts == page.fills == []
    page.current = 1
    page.show(CAT, 0)
    paint(page)
    assert page.texts == page.fills == []
    page.m.call(MOD + page.sym['mp_section'], VIEW)
    assert page.m.calls(CLEAR) == [], 'never shown: nothing to bring back'


def test_the_pages_cover_every_level_once():
    names = [n for _, cols in PAGES for n, _ in cols if n]
    levels = [n for n, s in SETTINGS.items() if s.max == om.STEPS - 1]
    assert sorted(names) == sorted(levels) and len(names) == len(set(names)) == 38
    assert [t for t, _ in PAGES] == [b'Mixer: ' + n for n in (b'Main L', b'Main R', b'Send L', b'Send R', b'Phones L',
                                                             b'Phones R', b'In Block L', b'In Block R')]


def test_the_firmware_hosts_the_mixer_in_one_section(m4emu):
    rd, on = built({'HX_USB_MONITOR': '1', 'HX_IO_MIX': '1'})
    assert 'mixer_page' in on
    assert all(getattr(m, 'MENU', True) is False for m in (om, im))
    for fn, stock in ((mp.TURN, mp.TURN_STOCK), (mp.KEY, mp.KEY_STOCK), (mp.PAGE, mp.PAGE_STOCK), (mp.TOP, mp.TOP_STOCK),
                      (mp.LIST, mp.LIST_STOCK)):
        assert rd(fn, 4) != stock[:4], f'{fn:#x} hooked'
