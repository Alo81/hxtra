"""tools/features/mixer_meter.py and src/m4/mixer_meter.s in unicorn: the DSP's frame words kept, a paint asked for while the
strip shows, the strip drawn over the shown buffer's top rows (bars at the meters' dB, a held clip red), and what was under it put
back before the next paint; and the firmware it builds."""
import math
import struct

import pytest

import features
import setting_ids
from features import mixer_meter as mm
from firmware import branch_target, built

MODS = features.load()
IDS = setting_ids.by_name()
MOD = 0x28e60000
TOGGLE = 0x28e5f000
SHOWING = 0x28e5e000                        # a stand-in for mixer_page.s mp_showing: answers Strip.page
FRAME = 0x28a00000
FB0, FB_SIZE, FB_INDEX = 0x28d1ce98, 0x25800, 0x281f322c
REDRAW = 0x28db8508
LCD, UPBASE, UPCURR, SLEEP = 0x40008000, 0x40008010, 0x4000802c, 0x28e24c58
Y0 = 210
_code = {}


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def swap(u):
    return ((u >> 16) | (u << 16)) & 0xffffffff


class Strip:
    def __init__(self, m4emu, toggle=TOGGLE, showing=SHOWING, bench=False):
        key = (toggle, showing, bench)
        if key not in _code:
            _code[key] = m4emu.assemble('src/m4/mixer_meter.s', MODS, IDS,
                                        inc={'mixer_meter.inc': mm.inc(toggle, showing, bench)})
        code, self.sym = _code[key]
        self.m = m4emu.M4(code, MOD)
        self.m.stub(REDRAW)
        self.m.map(LCD, 0x1000)
        self.m.u32(UPCURR, 0)                 # the panel reading no framebuffer
        self.scan_left = None                 # after this many more sleeps, the panel leaves (None: never)
        self.m.stub(SLEEP, self._sleep)
        self.page = -1
        if showing:
            self.m.stub(SHOWING, lambda m: m.reg('r0', self.page))
        self.m.u32(TOGGLE, 0)
        self.m.u32(FB_INDEX, 0)
        self.count = 0

    def _sleep(self, m):
        if self.scan_left is not None:
            self.scan_left -= 1
            if self.scan_left <= 0:
                m.u32(UPCURR, 0)
                m.u32(UPBASE, 0)

    def on(self, v=1):
        self.m.u32(TOGGLE, v)

    def frame(self, peaks, clips=(), tag=0x4D, bench=()):
        """A frame from the DSP: word 219 the tag and a new count, 220..229 the peaks (bit 31 for the meters in clips)."""
        self.count += 1
        self.m.write(FRAME, bytes(1024))
        self.m.u32(FRAME + 4 * 219, swap((tag << 24) | self.count))
        for i, p in enumerate(peaks):
            self.m.u32(FRAME + 4 * (220 + i), swap(f2u(p) | (0x80000000 if i in clips else 0)))
        for i, v in enumerate(bench):
            self.m.u32(FRAME + 4 * (230 + i), swap(v))
        self.m.call(self.sym['mm_frame'] + MOD, 0, FRAME)

    def paint(self, k=0, under=None):
        """The UI loop on buffer k: its lock (mm_restore), the views' paint (under(fb), if any), the show (mm_show)."""
        self.m.u32(FB_INDEX, k)
        self.m.call(self.sym['mm_restore'] + MOD, 0x281f3230)
        fb = FB0 + FB_SIZE * k
        if under:
            under(self.m, fb)
        self.m.call(self.sym['mm_show'] + MOD, fb)
        return fb

    def px(self, fb, x, row):
        """The pixel at x, row rows down from the top of the screen."""
        return struct.unpack('<H', self.m.read(fb + 2 * (240 * x + 239 - row), 2))[0]

    def low(self, fb, x, row):
        """The pixel at x, row rows down from the top of the bottom strip (rows 0..29 of the screen's bottom 30)."""
        return self.px(fb, x, 210 + row)


def fill(m, fb, colour):
    m.write(fb, struct.pack('<H', colour) * (320 * 240))


def bar_px(db):
    return max(0, min(mm.BAR_W, math.floor(db) + mm.ZERO))


L_ROW, R_ROW, NAME_ROW = 14, 23, 2            # rows down from the top: L's bar 11..17, R's 20..26, the name 2..8


def lit_count(s, fb, group, row):
    return sum(s.px(fb, 64 * group + 2 + c, row) == mm.rgb565(mm.lit(c)) for c in range(mm.BAR_W))


def test_off_it_draws_nothing(m4emu):
    s = Strip(m4emu)
    fill(s.m, FB0, 0x1234)
    s.frame([0.5] * 10)
    s.paint()
    assert all(s.px(FB0, x, r) == 0x1234 for x in (0, 100, 319) for r in range(30))


def test_on_it_draws_each_pairs_bars_at_their_db(m4emu):
    s = Strip(m4emu)
    s.on()
    peaks = [0.5, 0.25, 0.1, 0.01, 1.0, 0.001, 0.7, 0.3, 0.0, 2.0]   # MAIN L/R, SEND L/R, PHONES L/R, IN L/R, RTN L/R
    s.frame(peaks)
    fb = s.paint()
    for g, (name, li, ri) in enumerate(mm.GROUPS):
        for i, row in ((li, L_ROW), (ri, R_ROW)):
            p = peaks[i]
            want = bar_px(20 * math.log10(p)) if p else 0
            got = lit_count(s, fb, g, row)
            assert abs(got - want) <= 1, (name, i, got, want)      # the log2 estimate is within 0.5 dB


def test_the_names_are_drawn_white(m4emu):
    s = Strip(m4emu)
    s.on()
    s.frame([0.0] * 10)
    fb = s.paint()
    white = mm.rgb565(mm.WHITE)
    for g, (name, _, _) in enumerate(mm.GROUPS):
        cols = mm.label_columns(name)
        for c in range(mm.BAR_W):
            for bit in range(7):
                want = white if cols[c] >> bit & 1 else 0
                assert s.px(fb, 64 * g + 2 + c, NAME_ROW + bit) == want, (name, c, bit)


def test_a_held_clip_lights_the_top_6_px_red_and_the_name(m4emu):
    s = Strip(m4emu)
    s.on()
    s.frame([0.01] * 10, clips={0})            # MAIN L
    fb = s.paint()
    red = mm.rgb565(mm.RED)
    g = 2
    assert [s.px(fb, 64 * g + 2 + c, L_ROW) for c in range(mm.ZERO, mm.BAR_W)] == [red] * 6
    assert s.px(fb, 64 * g + 2 + mm.ZERO, R_ROW) != red
    assert s.px(fb, 64 * g + 2, NAME_ROW + 3) == red               # M's first column, all lit
    assert s.px(fb, 64 * 3 + 2 + 1, NAME_ROW + 3) == mm.rgb565(mm.WHITE)   # SEND's S


def test_it_asks_for_a_paint_every_32_frames_while_on_and_once_on_each_change(m4emu):
    s = Strip(m4emu)
    for _ in range(64):
        s.frame([0.0] * 10)
    assert s.m.calls(REDRAW) == []
    s.on()
    s.frame([0.0] * 10)
    assert len(s.m.calls(REDRAW)) == 1 and s.m.calls(REDRAW)[0][:2] == (0, 1)
    for _ in range(64):
        s.frame([0.0] * 10)
    assert len(s.m.calls(REDRAW)) == 1 + 2
    s.on(0)
    s.frame([0.0] * 10)
    assert len(s.m.calls(REDRAW)) == 4


def test_what_was_under_the_strip_comes_back(m4emu):
    s = Strip(m4emu)
    fill(s.m, FB0, 0x1111)
    s.on()
    s.frame([0.5] * 10)
    s.paint(0)
    assert s.px(FB0, 70, L_ROW) != 0x1111
    s.m.write(FB0 + FB_SIZE, s.m.read(FB0, FB_SIZE))     # the loop's GPDMA copy into the next buffer
    s.on(0)

    def widget(m, fb):                                   # a view paints one pixel under the strip
        m.write(fb + 2 * (240 * 5 + 239 - 4), struct.pack('<H', 0x2222))
    fb = s.paint(1, widget)
    assert s.px(fb, 5, 4) == 0x2222
    assert all(s.px(fb, x, r) == 0x1111 for x in (0, 70, 200, 319) for r in range(30) if (x, r) != (5, 4))


def test_stale_meters_read_nothing(m4emu):
    s = Strip(m4emu)
    s.on()
    s.frame([0.5] * 10)
    for _ in range(600):
        s.m.call(s.sym['mm_frame'] + MOD, 0, FRAME)      # the same count: the DSP stopped
    fb = s.paint()
    assert lit_count(s, fb, 2, L_ROW) == 0
    assert s.px(fb, 100, 29) == mm.rgb565(mm.STALE), 'the line under the strip red'


def test_the_line_under_the_strip_is_grey_while_meters_arrive(m4emu):
    s = Strip(m4emu)
    s.on()
    s.frame([0.5] * 10)
    fb = s.paint()
    assert {s.px(fb, x, 29) for x in range(320)} == {mm.rgb565(mm.SEP)}


def test_a_frame_without_the_tag_is_ignored(m4emu):
    s = Strip(m4emu)
    s.on()
    s.frame([0.5] * 10)
    s.frame([0.0] * 10, tag=0x12)
    fb = s.paint()
    assert lit_count(s, fb, 2, L_ROW) == bar_px(20 * math.log10(0.5))


def test_without_long_press_it_uses_its_own_word(m4emu):
    s = Strip(m4emu, toggle=0)
    s.frame([0.5] * 10)
    fill(s.m, FB0, 0x1234)
    s.paint()
    assert s.px(FB0, 70, L_ROW) == 0x1234


def test_the_build_hooks_the_frame_the_paint_lock_and_the_show():
    rd, on = built({'HX_USB_MONITOR': '1', 'HX_IO_MIX': '1', 'HX_LONG_PRESS': '1'})
    assert 'mixer_meter' in on
    assert branch_target(mm.SHOW, rd(mm.SHOW, 4)) != mm.SHOW_FN
    assert branch_target(mm.LOCK, rd(mm.LOCK, 4)) != mm.LOCK_FN
    assert struct.unpack('<I', rd(mm.RX_CB_LIT, 4))[0] != mm.RX_CB


def test_on_a_drawn_mixer_page_it_draws_at_the_bottom_whatever_the_on_word(m4emu):
    s = Strip(m4emu)
    fill(s.m, FB0, 0x1234)
    s.page = 3
    s.frame([0.5] * 10)
    fb = s.paint()
    assert all(s.px(fb, x, r) == 0x1234 for x in (0, 70, 319) for r in range(30)), 'the top as it was'
    g = 2
    n = sum(s.low(fb, 64 * g + 2 + c, L_ROW) == mm.rgb565(mm.lit(c)) for c in range(mm.BAR_W))
    assert n == bar_px(20 * math.log10(0.5))
    assert s.low(fb, 100, 29) == mm.rgb565(mm.SEP)
    s.on()
    fb = s.paint()
    assert all(s.px(fb, x, r) == 0x1234 for x in (0, 70, 319) for r in range(30)), 'on, still only the bottom'


def test_leaving_the_mixer_page_puts_the_bottom_rows_back(m4emu):
    s = Strip(m4emu)
    fill(s.m, FB0, 0x1111)
    s.page = 0
    s.frame([0.5] * 10)
    s.paint(0)
    s.m.write(FB0 + FB_SIZE, s.m.read(FB0, FB_SIZE))
    s.page = -1
    fb = s.paint(1)
    assert all(s.low(fb, x, r) == 0x1111 for x in (0, 70, 200, 319) for r in range(30))


def test_drawn_on_the_mixer_page_it_asks_for_paints(m4emu):
    s = Strip(m4emu)
    s.page = 1
    s.frame([0.0] * 10)
    s.paint()
    s.m.log.clear()
    for _ in range(64):
        s.frame([0.0] * 10)
    assert len(s.m.calls(REDRAW)) == 2


def digit_columns(n):
    cols = []
    for ch in str(n):
        cols += list(mm.DIGITS[int(ch)]) + [0]
    return (cols + [0] * mm.BAR_W)[:mm.BAR_W]


def test_a_bench_image_draws_each_tests_least_and_most_in_place_of_the_names_and_l_bars(m4emu):
    s = Strip(m4emu, bench=True)
    s.on()
    nums = [7, 12, 290, 301, 1234, 98765, 3, 4294967295, 0, 55]
    s.frame([0.5] * 10, bench=nums)
    fb = s.paint()
    white = mm.rgb565(mm.WHITE)
    for g in range(5):
        for k, row0 in ((0, NAME_ROW), (1, L_ROW - 3)):
            cols = digit_columns(nums[2 * g + k])
            for c in range(mm.BAR_W):
                for bit in range(7):
                    want = white if cols[c] >> bit & 1 else 0
                    assert s.px(fb, 64 * g + 2 + c, row0 + bit) == want, (g, k, c, bit)


def test_colours_are_the_lcd_pixel_order():
    """Red comes out red on the unit: the packing is image_store.pixel_rgb's inverse."""
    import image_store
    for c in (mm.RED, mm.GREEN, mm.YELLOW, mm.STALE):
        r, g, b = image_store.pixel_rgb(mm.rgb565(c))
        assert abs(r - (c >> 16)) < 9 and abs(g - (c >> 8 & 255)) < 5 and abs(b - (c & 255)) < 9, hex(c)


def test_the_restore_waits_while_the_panel_still_reads_the_buffer(m4emu):
    """A buffer shown last stays on the panel until its next frame: the restore waits for UPCURR to leave it, at most
    50 sleeps of 1 ms, so the strip's rows never go back to the views' on screen (the flicker seen on the unit)."""
    s = Strip(m4emu)
    s.on()
    s.frame([0.5] * 10)
    fb = s.paint(0)
    s.m.u32(FB_INDEX, 1)
    s.m.u32(UPCURR, FB0 + FB_SIZE + 0x1000)        # the panel in the middle of buffer 1
    s.scan_left = 5
    s.m.log.clear()
    s.m.call(s.sym['mm_restore'] + MOD, 0x281f3230)
    assert s.m.stray is None
    assert s.m.u32(UPCURR) == 0 and len(s.m.calls(SLEEP)) == 5 and set(s.m.calls(SLEEP)[0][:1]) == {1000}, 'slept 1 ms at a time until the panel left'
    s.m.u32(UPCURR, FB0 + FB_SIZE + 0x1000)
    s.scan_left = None
    s.m.log.clear()
    s.m.call(s.sym['mm_restore'] + MOD, 0x281f3230)
    assert len(s.m.calls(SLEEP)) == 50, 'gave up after 50 ms'
    s.m.u32(UPCURR, FB0 + 0x1000)                  # the panel on another buffer: no wait
    s.m.log.clear()
    s.m.call(s.sym['mm_restore'] + MOD, 0x281f3230)
    assert s.m.calls(SLEEP) == []


def test_the_restore_waits_while_the_buffer_is_the_panels_next(m4emu):
    """With paints faster than frames the driver keeps only the newest buffer shown, so the buffer about to be painted can be
    the one the panel takes next (UPBASE): the restore waits for that too (seen on the unit, a knob turned on an edit view)."""
    s = Strip(m4emu)
    s.on()
    s.frame([0.5] * 10)
    s.paint(0)
    s.m.u32(FB_INDEX, 1)
    s.m.u32(UPBASE, FB0 + FB_SIZE)                 # buffer 1 next, the panel reading none now
    s.scan_left = 3
    s.m.log.clear()
    s.m.call(s.sym['mm_restore'] + MOD, 0x281f3230)
    assert s.m.stray is None
    assert s.m.u32(UPBASE) == 0 and len(s.m.calls(SLEEP)) == 3
