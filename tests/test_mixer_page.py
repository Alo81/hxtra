"""tools/features/mixer_page.py and src/m4/mixer_page.s: the Mixer section's drawn pages in unicorn (a turn or press on one is the
mixer's, stepped as the stock step steps, stored and told to the view, and taken from the stock handler; anything else is left to
it; PAGE> and PAGE< go round at the section's ends; Global Settings left in the Mixer opens at Ins/Outs; the paint draws the page
over the screen while Global Settings shows it; leaving a drawn page brings the stock screen back), and the firmware it builds."""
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
LAST = mp.FIRST + 8 - 1
CHANGED, REDRAW, CLEAR, IS_CURRENT = 0x28dceb30, 0x28db8508, 0x28db8554, 0x28d96134
TEXT_INVAL, IMAGE_INVAL, FILL, TEXT = 0x28e24be0, 0x28e24c80, 0x100017e8, 0x28db7aa4
SETTINGS_CTX, STEP_MATH = 0x28e007ec, 0x28dfe6a8
PAGE_PAINT, TOP_UPDATE, SECTION_SET, LOCK, UNLOCK = 0x28dce854, 0x28dcf4d8, 0x28dcf53c, 0x28e24970, 0x28e24ae8
VIEW, TOP, EVENT = 0x28a00000, 0x28a01000, 0x28a02000
FB = 0x28d1ce98
SETTINGS = {f'{features.name(m)}.{s.key}': s for m in (om, im) for s in m.SETTINGS}
PAGES = mp.pages()
_code = {}


class Page:
    """mixer_page.s with GET_VALUE answering self.values (by ID; absent: unset), the engine's store into it, the stock step as
    4 counts a step with the counts shared, and the UI logged."""

    def __init__(self, m4emu):
        if 'mp' not in _code:
            _code['mp'] = m4emu.assemble('src/m4/mixer_page.s', MODS, IDS, virt_set=VSET,
                                         inc={'mixer_page.inc': mp.inc(CAT, SETTINGS, IDS) + f'.equ ML_HELD, {HELD:#x}\n.equ ML_FORGET, {FORGET | 1:#x}\n'})
        code, self.sym = _code['mp']
        self.m = m4emu.M4(code, MOD)
        self.values, self.stored, self.texts, self.fills = {}, [], [], []
        self.current, self.counts = 1, 0
        self.m.stub(GET_VALUE, self.get_value)
        self.m.stub(VSET, self.vset)
        self.m.stub(IS_CURRENT, lambda m: m.reg('r0', self.current if m.reg('r0') == 3 else 0))
        self.m.stub(TEXT, self.text)
        self.m.stub(FILL, self.fill)
        self.m.stub(STEP_MATH, self.step)
        for fn in (CHANGED, REDRAW, CLEAR, TEXT_INVAL, IMAGE_INVAL, SETTINGS_CTX, PAGE_PAINT, TOP_UPDATE, SECTION_SET, LOCK, UNLOCK):
            self.m.stub(fn)
        self.m.write(VIEW, bytes(0x50))
        self.m.u32(VIEW, TOP)
        self.show(CAT, mp.FIRST)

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

    def step(self, m):
        limits, cur, delta = m.reg('r1'), m.reg('r2'), m.reg('r3')
        delta -= (delta & 0x80000000) << 1
        out, cls, how = m.stack_args(3)
        kind, value = struct.unpack('<BxxxI', m.read(cur, 8))
        top = struct.unpack('<I', m.read(limits + 28, 4))[0]
        assert kind == 2 and (cls, how) == (0, 1) and m.read(limits + 24, 1)[0] == 2
        self.counts += delta
        steps = int(self.counts / 4)
        self.counts -= 4 * steps
        m.write(out, struct.pack('<BxxxI', 2, max(0, min(top, value + steps))))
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

    def page(self):
        return tuple(self.m.read(VIEW + 0xa, 2))


@pytest.fixture
def page(m4emu):
    return Page(m4emu)


def ident(page_no, col):
    return IDS[PAGES[page_no][1][col][0]]


KNOB_COLUMN = {0: 0, 1: 1, 2: 2, 4: 3, 3: 4}    # Knobs 1..3, the Lower Knob (code 4) the fourth source, the Upper (3) the level


@pytest.mark.parametrize('knob', [0, 1, 2])
def test_knobs_1_to_3_step_as_a_stock_setting(page, knob):
    pid = ident(0, KNOB_COLUMN[knob])
    page.values[pid] = 30
    assert page.turn(knob, 3) == 9 and page.stored == [], 'taken from the stock handler; under a step'
    assert page.turn(knob, 1) == 9 and page.stored == [(pid, 31)]
    assert page.told() == [(VIEW, pid)] and tuple(page.m.calls(REDRAW)[-1][:2]) == (0, 1)
    page.turn(knob, -8)
    assert page.stored[-1] == (pid, 29)


@pytest.mark.parametrize('knob', [3, 4])
def test_the_upper_and_lower_knob_step_once_a_detent(page, knob):
    pid = ident(0, KNOB_COLUMN[knob])
    page.values[pid] = 30
    page.turn(knob, 1)
    assert page.stored == [(pid, 31)], 'one count is one detent on these'
    page.turn(knob, -3)
    assert page.stored[-1] == (pid, 28)


def test_a_turn_clamps_and_stores_nothing_unchanged(page):
    pid = ident(2, 0)                       # Send L, A Left
    page.show(CAT, mp.FIRST + 2)
    page.values[pid] = 72
    page.turn(0, 40)
    assert page.stored == [(pid, 73)]
    page.turn(0, 4)
    assert page.stored == [(pid, 73)], 'at +12 dB already'
    page.turn(0, -400)
    assert page.stored[-1] == (pid, 0)


@pytest.mark.parametrize('section, pg, mode', [(CAT, 0, 0), (CAT, mp.FIRST - 1, 0), (CAT - 1, mp.FIRST, 0),
                                                    (CAT, mp.FIRST, 1), (CAT, mp.FIRST + len(PAGES), 0)])
def test_off_a_drawn_page_the_stock_handlers_have_it_all(page, section, pg, mode):
    page.show(section, pg, mode)
    for knob in range(5):
        assert page.turn(knob, 8) == knob
        assert page.press(knob) == knob
    assert page.stored == [] and page.told() == []


def test_the_other_keys_and_the_releases_stay_stock(page):
    for code in (5, 6, 7, 8):
        assert page.press(code) == code
    for code in range(7):
        assert page.press(code, kind=2) == code
    assert page.turn(5, 4) == 5
    assert page.stored == [] and page.m.calls(PAGE_PAINT) == []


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
    page.press(4)                           # the Lower Knob's: B Right, Off by default
    assert page.stored[-1] == (ident(0, 3), om.STEP_0DB)


def test_on_an_input_page_the_upper_knob_is_nobodys(page):
    page.show(CAT, mp.FIRST + 6)                   # In Block L
    assert page.turn(3, 8) == 9 and page.press(3) == 3
    assert page.stored == []
    page.turn(0, 4)
    assert page.stored == [(IDS['input_mixer.l_main_l'], om.STEP_0DB + 1)]


def release(page, code, held=1):
    page.m.write(VIEW + 0x46, bytes([held if code == 7 else 0, held if code == 8 else 0]))
    return page.press(code, kind=2)


@pytest.mark.parametrize('code, at, to', [(8, LAST, 0), (7, 0, LAST)])
def test_page_steps_go_round_at_the_sections_ends(page, code, at, to):
    page.show(CAT, at)
    release(page, code)
    assert page.page() == (CAT, to)
    assert page.m.read(VIEW + 0x46, 2) == bytes(2), 'the stock release finds nothing to step'
    assert [c[0] for c in page.m.calls(PAGE_PAINT)] == [VIEW] and [c[0] for c in page.m.calls(TOP_UPDATE)] == [TOP]
    assert len(page.m.calls(LOCK)) == len(page.m.calls(UNLOCK)) == 1


@pytest.mark.parametrize('code, at, held, section', [(8, LAST - 1, 1, CAT), (7, mp.FIRST, 1, CAT), (8, LAST, 0, CAT),
                                                     (8, 3, 1, CAT - 1), (7, 0, 1, CAT - 1)])
def test_elsewhere_the_page_steps_stay_stock(page, code, at, held, section):
    page.show(section, at)
    release(page, code, held)
    assert page.page() == (section, at) and page.m.calls(PAGE_PAINT) == []
    assert page.m.read(VIEW + 0x46 + (code == 8), 1)[0] == held


def test_back_from_forget_alls_dialog_the_mixer_page_stays_once(page):
    dlg_kind = 0x28128244
    page.m.write(dlg_kind, bytes([5]))      # src/m4/usb_monitor.s ml_dlg_open's kind
    page.show(CAT, mp.FIRST - 1)
    page.m.call(MOD + page.sym['mp_enter'], 0, 1, VIEW)
    assert page.page() == (CAT, mp.FIRST - 1) and page.m.calls(SECTION_SET) == []
    assert page.m.read(dlg_kind, 1) == bytes([0xff]), 'seen: the next Global Settings opens as before'
    page.m.call(MOD + page.sym['mp_enter'], 0, 1, VIEW)
    assert page.page() == (0, 0)


def test_global_settings_left_in_the_mixer_opens_at_ins_outs(page):
    page.show(CAT, 4)
    page.m.call(MOD + page.sym['mp_enter'], 0, 1, VIEW)
    assert page.page() == (0, 0) and [tuple(c[:2]) for c in page.m.calls(SECTION_SET)] == [(TOP, 0)]
    page.show(CAT - 2, 1)
    page.m.call(MOD + page.sym['mp_enter'], 0, 1, VIEW)
    assert page.page() == (CAT - 2, 1) and len(page.m.calls(SECTION_SET)) == 1, 'another section: as it was'


def paint(page, sym='mp_draw'):
    page.texts.clear()
    page.fills.clear()
    page.m.call(MOD + page.sym[sym], FB, TOP if sym == 'mp_draw_top' else FB)


def test_the_paint_draws_the_page_over_the_whole_screen(page):
    page.values = {ident(0, 0): 73, ident(0, 1): 0, ident(0, 2): om.STEP_0DB, ident(0, 3): 1, ident(0, 4): om.STEP_0DB - 6}
    page.turn(0, 0)                         # the view, noted
    paint(page)
    assert page.fills[0] == (0, 0, 320, 240, 0), 'black first'
    words = [t[0] for t in page.texts]
    assert words[:2] == ['Main L', 'Level -6dB']
    assert page.texts[0][1:] == (6, 238, 1, mp.WHITE, 6) and page.texts[1][1:] == (314, 238, 1, mp.WHITE, 8)
    assert words[-8:] == ['A Left', '+12dB', 'A Right', 'Off', 'B Left', '0dB', 'B Right', '-60dB']
    bottom = [f for f in page.fills if f[1] == 40]
    assert bottom[0] == (8, 40, 64, 10, mp.DIM) and bottom[1] == (8, 40, 64, 10, mp.BAR), 'A Left full'
    assert (88, 40, 64, 10, mp.DIM) in bottom and not any(b[0] == 88 and b[4] == mp.BAR for b in bottom), 'Off: no lit part'


def test_the_top_half_shows_every_output_the_shown_one_lit(page):
    page.show(CAT, mp.FIRST + 3)                   # Send R
    page.values = {ident(3, 0): 73, ident(0, 0): 73}
    page.turn(0, 0)
    paint(page)
    faders = [f for f in page.fills if f[1] == 152]
    assert len([f for f in faders if f[4] in (0x404040, 0x1c1c1c)]) == 6 * 5 + 2 * 4, 'a back for every level'
    assert (3 * 40 + 4, 152, 5, 38, mp.BAR) in faders and (4, 152, 5, 38, 0x505050) in faders, 'Send R lit, Main L faint'
    assert (3 * 40 + 4 + 4 * 7, 152, 5, 38 * om.STEP_0DB // 73, mp.WHITE) in faders, "Send R's own level"
    sides = [t for t in page.texts if t[2] == 146]
    assert [t[0] for t in sides] == ['L', 'R'] * 4 and [t[1] for t in sides] == [20 + 40 * g for g in range(8)]
    assert [t[4] for t in sides].count(mp.WHITE) == 1 and sides[3][4] == mp.WHITE
    pairs = [t for t in page.texts if t[2] == 214]
    assert [(t[0], t[1], t[4]) for t in pairs] == [('Main', 40, mp.FAINT), ('Send', 120, mp.WHITE), ('Phones', 200, mp.FAINT),
                                                   ('In Blk', 280, mp.FAINT)]


def test_the_top_views_paint_draws_it_too_and_notes_the_view(page):
    page.m.call(MOD + page.sym['mp_section'], VIEW)     # a drawn page shown
    paint(page, 'mp_draw_top')
    assert page.texts and page.fills[0] == (0, 0, 320, 240, 0)
    page.show(CAT, 0)
    page.m.call(MOD + page.sym['mp_section'], VIEW)     # leaving: under the step's widget lock, nothing yet (the frame
    assert page.m.calls(CLEAR) == []                    # clear takes the UI loop's paint lock: test_snapshot_mixer_lock.py)
    page.m.call(MOD + page.sym['mp_done'], EVENT, VIEW)  # the handler done: the top view's widgets drawn again
    assert [c[0] for c in page.m.calls(TEXT_INVAL)] == [TOP + 8, TOP + 0x60, TOP + 0x90]
    assert [c[0] for c in page.m.calls(IMAGE_INVAL)] == [TOP + 0x110 + 0x24 * k for k in range(6)]
    assert len(page.m.calls(CLEAR)) == 1 and tuple(page.m.calls(REDRAW)[-1][:2]) == (1, 1)


@pytest.mark.parametrize('db', [-60, -9, -1, 1, 10, 12])
def test_a_values_text_is_its_db(page, db):
    page.values[ident(0, 0)] = om.STEP_0DB + db
    page.turn(0, 0)
    paint(page)
    assert page.texts[-8][0] == 'A Left' and page.texts[-7][0] == f'{db:+d}dB'


def test_an_input_page_has_no_level_in_its_title(page):
    page.show(CAT, mp.FIRST + 7)
    page.turn(0, 0)
    paint(page)
    assert page.texts[0][0] == 'In Block R' and not any(t[0].startswith('Level') for t in page.texts)
    assert [t[0] for t in page.texts[-8::2]] == ['Input L', 'Input R', 'Rtn L', 'Rtn R']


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
    assert [t for t, _ in PAGES] == [b'Main L', b'Main R', b'Send L', b'Send R', b'Phones L', b'Phones R', b'In Block L',
                                     b'In Block R']


def test_the_firmware_hosts_the_mixer_in_one_section(m4emu):
    from features import io_mixer
    rd, on = built({'HX_USB_MONITOR': '1', 'HX_IO_MIX': '1'})
    assert 'mixer_page' in on
    assert all(getattr(m, 'MENU', True) is False for m in (om, im, io_mixer)), 'the mixer is in no other section'
    for fn, stock in ((mp.TURN, mp.TURN_STOCK), (mp.KEY, mp.KEY_STOCK), (mp.PAGE, mp.PAGE_STOCK), (mp.TOP, mp.TOP_STOCK),
                      (mp.LIST, mp.LIST_STOCK)):
        assert rd(fn, 4) != stock[:4], f'{fn:#x} hooked'


def test_long_press_mixer_opens_at_the_first_drawn_page(page):
    page.show(CAT | 0x80, 5)                # src/m4/long_press.s open_mixer's mark
    page.m.call(MOD + page.sym['mp_enter'], 0, 1, VIEW)
    assert page.page() == (CAT, mp.FIRST) and [tuple(c[:2]) for c in page.m.calls(SECTION_SET)] == [(TOP, CAT)]


HELD = 0x28700000                           # MIDI Learn's held level (src/m4/usb_monitor.s ml_held)
FORGET = 0x28d90500                         # and its ml_forget


def test_action_held_and_a_knob_press_forgets_its_level_and_nothing_else(page):
    page.m.write(HELD, bytes(2))
    forgot = []
    page.m.stub(FORGET, lambda m: forgot.append(m.reg('r0')))
    pid = ident(0, 1)
    page.values[pid] = 30
    page.m.write(VIEW + 0x45, b'\x01')      # ACTION down
    assert page.press(1) == 3, 'taken from the stock handler'
    assert forgot == [pid] and page.stored == [] and held(page) == 0, 'no reset, no hold'
    assert page.m.read(VIEW + 0x45, 1) == b'\x00', 'its release opens no action panel'
    page.press(1)
    assert forgot == [pid] and [s[0] for s in page.stored] == [pid], 'without ACTION: the reset, as before'


def held(page):
    return struct.unpack('<H', page.m.read(HELD, 2))[0]


def test_a_knob_held_down_arms_midi_learn_for_its_level_until_a_release(page):
    page.m.write(HELD, bytes(2))
    for knob in range(5):
        pid = ident(0, KNOB_COLUMN[knob])
        page.press(knob)
        assert held(page) == pid, knob
        page.press(knob, kind=2)
        assert held(page) == 0
    page.press(0)
    page.press(7, kind=2)
    assert held(page) == 0, 'any release ends it'
    page.show(CAT, 0)
    page.press(0)
    assert held(page) == 0, 'off a drawn page: no level'


def test_panel_midi_is_page_2_slot_2_off_by_default():
    assert mp.PAGES[1] == ('mixer_page.learn_clear', 'mixer_page.panel_midi', None)
    s = {x.key: x for x in mp.SETTINGS}['panel_midi']
    assert s.values == (b'Off', b'On') and s.default == 0 and s.label == b'Panel\nMIDI'
    assert setting_ids.packing()[0x111] == (setting_ids.STORE, 9, 1)
