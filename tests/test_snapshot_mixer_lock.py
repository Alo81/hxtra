"""The Mixer page's lock order on the snapshot forget2_mixer2 (Global Settings > Mixer, page 2): the stock screen's return from a
drawn page clears the next frame buffer (0x28db8554), which takes the UI loop's paint lock (0x281f3d30). The UI loop holds that
lock while it paints the views, and each view's paint takes the widget lock (0x28e24970), so a clear made under the widget lock is
the reverse order: a deadlock when the loop is mid-paint (the drawn pages' meter strip asks for a paint about 30 times a second).
On the unit (HXtra_panel_midi_1, 2026-12-01) PAGE< from Main L to page 2 froze the screen, USB stopped answering, and the
watchdog reset the unit to stock about 45 s later (.superpowers/sdd/2026-12-01-panel-midi/debug-stock-fallback.md). Stock
clears only outside the widget lock (the top view's show 0x28dcf604, 0x28d99b10). The emulated run stubs the locks: the test
counts the widget lock's depth at every clear."""
import struct

import snapemu

POST, REQUESTS = 0x28db8830, 0x28d93db4
GS = 0x2812957c                                # the Global Settings view (+0xa section, +0xb page)
WIDGET_LOCK, WIDGET_UNLOCK = 0x28e24970, 0x28e24ae8
PRESS, RELEASE = 1, 2
PAGE_LEFT, PAGE_RIGHT = 7, 8


def post(s, cls, code, value):
    s.call(POST, s.scratch(struct.pack('<BBBBi', cls, code, 0, 0, value)), steps=40_000_000)


def press(s, code):
    post(s, 1, code, PRESS)
    post(s, 1, code, RELEASE)
    s.call(REQUESTS, steps=40_000_000)


def watch(s):
    """-> clears: the widget lock's depth at each frame clear, and the depth now as clears' last item via depth()."""
    depth, clears = [0], []

    def lock(m):
        depth[0] += 1

    def unlock(m):
        depth[0] -= 1

    stock_clear = s.stubs[snapemu.FB_CLEAR]

    def clear(m):
        clears.append(depth[0])
        stock_clear(m)
    s.stub(WIDGET_LOCK, lock)
    s.stub(WIDGET_UNLOCK, unlock)
    s.stub(snapemu.FB_CLEAR, clear)
    return clears, depth


def test_page_left_from_main_l_clears_the_frame_outside_the_widget_lock(snapshot):
    s = snapshot('forget2_mixer2')
    page = s.u8(GS + 0xb)
    clears, depth = watch(s)
    press(s, PAGE_RIGHT)                       # page 2 -> Main L, the first drawn page
    assert s.u8(GS + 0xb) == page + 1
    del clears[:]
    press(s, PAGE_LEFT)                        # Main L -> page 2: the stock screen back
    assert s.u8(GS + 0xb) == page
    assert clears, 'the stock screen comes back with a clear'
    assert clears == [0] * len(clears), f'a frame clear under the widget lock (depths {clears})'
    assert depth[0] == 0


def test_page_right_wrapping_from_the_last_page_clears_the_frame_outside_the_widget_lock(snapshot):
    s = snapshot('forget2_mixer2')
    clears, depth = watch(s)
    press(s, PAGE_LEFT)                        # page 2 -> Ins/Outs (page 0, stock)
    assert s.u8(GS + 0xb) == 0
    press(s, PAGE_LEFT)                        # wraps to the last drawn page (mp_release)
    last = s.u8(GS + 0xb)
    assert last > 2
    del clears[:]
    press(s, PAGE_RIGHT)                       # wraps back to Ins/Outs: the stock screen back
    assert s.u8(GS + 0xb) == 0
    assert clears, 'the stock screen comes back with a clear'
    assert clears == [0] * len(clears), f'a frame clear under the widget lock (depths {clears})'
    assert depth[0] == 0


def test_the_stock_page_is_whole_when_the_ui_loop_paints_before_the_restore(snapshot):
    """The restore now runs after the handler has let the widget lock go, so the UI loop can paint the stock page's columns
    first (and take them as drawn) before the clear wipes the buffer: the restore paints the page again. Seen on the unit
    (HXtra_panel_midi_2's first image, run dbg_4b): page 2's top drawn, its bottom half black until the next press."""
    PAGE, TOP_UPDATE = 0x28dce854, 0x28dcf4d8
    screens = []
    for paint_between in (False, True):
        s = snapshot('forget2_mixer2')
        press(s, PAGE_RIGHT)                   # Main L
        fb = snapemu.FB0 + snapemu.FB_BYTES * s.u32(snapemu.FB_NEXT)
        snapemu.screen(s, fb)
        s.u8(GS + 0xb, s.u8(GS + 0xb) - 1)     # the stock PAGE< step: the page, its paint, the top view (under the lock)
        s.call(PAGE, GS)
        s.call(TOP_UPDATE, s.u32(GS))
        if paint_between:
            snapemu.screen(s, fb)              # the UI loop paints as soon as the handler lets the lock go
        s.call(s.sym('mp_done'), s.scratch(bytes(8)), GS)      # after the handler: the restore (no event of ours)
        screens.append(snapemu.screen(s, fb))
    lit = [(f[120:] > 40).any(-1).sum() for f in screens]
    assert lit[0] > 1000, 'page 2 drawn'
    assert (screens[0] == screens[1]).all(), f'the bottom half lost to a paint before the restore (lit px {lit})'


def test_an_upper_knob_turn_on_a_drawn_page_stays_on_it_and_leaves_no_lock_held(snapshot):
    """The review expected the Upper Knob to leave a drawn page (the section change through TURN). It does not: mp_turn takes the
    turn of knob codes 0..4 for the page's own levels (the Upper Knob's is the output level) and hands the stock handler an
    ignored code, so the stock section step never runs. The turn (CC 41 of Panel MIDI, a class 2 event) keeps the section and
    the page, changes the level, and holds no widget lock afterwards, whatever clears it makes."""
    from test_snapshot_panel_midi import on
    s = on(snapshot('forget2_mixer2'))
    clears, depth = watch(s)
    press(s, PAGE_RIGHT)                       # Main L, the first drawn page
    where = (s.u8(GS + 0xa), s.u8(GS + 0xb))
    del clears[:]
    snapemu.midi_in(s, 0, 41, 65)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == where, 'the Upper Knob does not leave a drawn page'
    assert clears == [0] * len(clears), f'a frame clear under the widget lock (depths {clears})'
    assert depth[0] == 0


def test_leaving_a_drawn_page_by_view_clears_outside_the_widget_lock(snapshot):
    """VIEW (key 5) from a drawn page leaves Global Settings for another view: no clear under the widget lock, none left held."""
    s = snapshot('forget2_mixer2')
    clears, depth = watch(s)
    press(s, PAGE_RIGHT)
    del clears[:]
    press(s, 5)
    assert clears == [0] * len(clears), f'a frame clear under the widget lock (depths {clears})'
    assert depth[0] == 0
