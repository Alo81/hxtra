"""Panel MIDI's whole receive path on the snapshot emulator (tests/snapemu.py): a CC on the Base Channel through the stock MIDI
receiver 0x28d9b934, MIDI receive, um_midi and pm_cc, the key queue drained and posted as the drain task posts it, then the UI
task's turns (snapemu.settle: the message bus's deferred repaints and the requests), and the screen read back. Mixer > Panel MIDI
is set On through the build's hxtra_setting_set (pm_cc reads it at each CC). The snapshots (tools/unit/capture.py) hold Line 6's
code and data and stay local; the tests skip without them.

Views by the firmware's IDs (the view table 0x28e25098, docs/research/m4/home-screen.md): 0 gPlayViewID, the big preset name over
the footswitch strips (the manual's Performance view); 1 gEditViewID, the signal flow over the selected block's knobs, where
home_preset78 was captured (test_snapshot_panel.py's EDIT); 3 Global Settings; 6 Global EQ; 8 the preset list. VIEW steps
between 1 and 0."""
import struct

import pytest

import snapemu
from snapemu import midi_in
from test_snapshot_panel import CURRENT_VIEW, GS, MIDI_TEMPO_IDS, SETTING_GET, changed

PANEL_MIDI = 0x111                  # mixer_page.panel_midi's virtual ID (tools/setting_ids.py)
FS6_FUNCTION = 0xda                 # long_press.fs6_function (tools/setting_ids.py): 12 GlobalEQ (tools/features/long_press.py)
GLOBAL_EQ_FUNCTION = 12
FOOTSWITCH_MODE = 0x15              # setting 21
BASE_CHANNEL = 9
FS_HANDLER = 0x28dd1978             # the stock footswitch handler (event, object), a listener of the key class (long_press.py owns it)
LISTENERS = 0x281f5d50              # POST's listener lists, class c's at +8c: nodes {next, prev, fn, arg}
BANK_WAIT = 0x4f                    # the object's byte: a footswitch press held back for a two-switch bank step (modes 2, 3)
PRESSED = 0x78                      # the object's footswitch k pressed at +0x78 + k
FS1_CODE = 12
PLAY_VIEW, EDIT_VIEW, GLOBAL_VIEW, GLOBAL_EQ_VIEW, PRESET_LIST_VIEW = 0, 1, 3, 6, 8
# Setting 21's values (the order is the firmware's; docs/research/features/panel-midi.md, Panel MIDI's Task 5 report): the Play
# view's PAGE</PAGE> handler 0x28dc8618 steps it down / up through 0..3 with a wrap, and the unit steps Stomp, Scroll, Preset,
# Snapshot that way; the footswitch handler holds a press back for a bank step in 2 and 3 only (the bank modes, Preset then
# Snapshot), test_setting21_2_and_3_are_the_bank_modes.
MODES = {'Stomp': 0, 'Scroll': 1, 'Preset': 2, 'Snapshot': 3}
VIEW_CC, HOME_CC, LIST_CC, UPPER_PRESS_CC, HOLD_FS1_CC = 35, 0, 14, 40, 42   # CC 9: VIEW, Play view, Preset List, Upper Knob press, FS1 held
VKEY_CCS = range(47, 52)            # CC 9 = 47..51: FS6..FS10 pressed, key codes 32..36 (long_press.s's lp_event takes them)


def on(s):
    """Panel MIDI On in the snapshot s, the Base Channel at 1 (0-based 0) as the snapshots have it -> s."""
    assert setting(s, BASE_CHANNEL) == 0, 'the snapshots are on MIDI channel 1'
    s.call(s.sym('mixer_page.s:hxtra_setting_set'), PANEL_MIDI, 1, steps=snapemu.BIG_STEPS)
    assert s.call(s.sym('panel_midi.s:hxtra_setting_get'), PANEL_MIDI, 1, 0) == 1
    return s


def setting(s, sid):
    b = s.scratch(bytes(8), at=snapemu.STACK_TOP + 0x400)
    assert s.call(SETTING_GET, sid, b) == 0
    return struct.unpack('<BxxxI', s.read(b, 8))[1]


def footswitch_mode(s):
    return setting(s, FOOTSWITCH_MODE)


def fs_object(s):
    """The footswitch handler's object, as POST hands it: its node's arg in the key class's listener list (0x28128a80)."""
    head = LISTENERS + 8
    node = s.u32(head)
    while node != head:
        if s.u32(node + 8) & ~1 == FS_HANDLER:
            return s.u32(node + 12)
        node = s.u32(node)
    raise AssertionError('no footswitch handler among the key listeners')


def test_cc38_turns_knob1s_parameter_on_the_edit_view(snapshot):
    """Knob 1 is the Input block's Gate: 0 turns it Off, which greys Thresh and Decay, and the preset name gets its edited mark.
    The signal flow between stays as it was."""
    s = on(snapshot('home_preset78'))
    assert s.u8(CURRENT_VIEW) == EDIT_VIEW
    before, sent = snapemu.screen(s), len(s.sent)
    midi_in(s, 0, 38, 0)
    after = snapemu.screen(s)
    assert len(s.sent) > sent, 'the parameter reached the DSP'
    assert changed(before[120:], after[120:]) is not None, 'the knob values and labels repainted'
    assert changed(before[20:120], after[20:120]) is None, 'only the title (the edited mark) and the knob area'


def test_a_panel_cc_on_another_channel_does_nothing(snapshot):
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    assert midi_in(s, 5, 38, 0) == []
    assert midi_in(s, 5, 9, VIEW_CC) == []
    assert changed(before, snapemu.screen(s)) is None and s.u8(CURRENT_VIEW) == EDIT_VIEW


@pytest.mark.parametrize('value, mode', [(0, 'Stomp'), (1, 'Scroll'), (2, 'Preset'), (3, 'Snapshot')])
def test_cc37_sets_the_footswitch_mode(snapshot, value, mode):
    s = on(snapshot('home_preset78'))
    midi_in(s, 0, 37, value)
    assert footswitch_mode(s) == MODES[mode]


def test_setting21_2_and_3_are_the_bank_modes(snapshot):
    """The stock footswitch handler, given FS1's press, holds it back for a two-switch bank step (object +0x4f, FS1 pressed)
    with setting 21 at 2 or 3 and acts on it at once at 0 or 1 (0x28dd1978: `mode - 2 < 2`): 2 and 3 are Preset and Snapshot."""
    held = {}
    for value in range(4):
        s = on(snapshot('home_preset78'))
        midi_in(s, 0, 37, value)
        obj = fs_object(s)
        s.call(FS_HANDLER, s.scratch(struct.pack('<BBBBi', 1, FS1_CODE, 0, 0, 1)), obj, steps=snapemu.BIG_STEPS)
        held[value] = s.u8(obj + BANK_WAIT)
    assert held == {0: 0, 1: 0, 2: 1, 3: 1}


def test_cc9_35_presses_view_and_cc9_0_goes_to_the_play_view(snapshot):
    """VIEW steps from the Edit view (signal flow) to the Play view (the big preset name) and back, a view change through the UI
    task's requests and the frame clear; CC 9 = 0 asks for the Play view (0, panel 1) from either."""
    s = on(snapshot('home_preset78'))
    edit = snapemu.screen(s)
    assert midi_in(s, 0, 9, VIEW_CC) == [(1, 5, 1), (1, 5, 2)]
    play = snapemu.screen(s)
    assert s.u8(CURRENT_VIEW) == PLAY_VIEW and changed(edit, play) is not None
    midi_in(s, 0, 9, VIEW_CC)
    assert s.u8(CURRENT_VIEW) == EDIT_VIEW and (snapemu.screen(s) == edit).all(), 'back to the same Edit view'
    assert midi_in(s, 0, 9, HOME_CC) == []
    assert s.u8(CURRENT_VIEW) == PLAY_VIEW and (snapemu.screen(s) == play).all()
    midi_in(s, 0, 9, HOME_CC)
    assert s.u8(CURRENT_VIEW) == PLAY_VIEW and (snapemu.screen(s) == play).all(), 'already there: nothing changes'


@pytest.mark.parametrize('snap', ['home_preset78', 'gs_midi_tempo'])
def test_cc9_0_lands_on_the_play_view_from_edit_and_global_settings(snapshot, snap):
    s = on(snapshot(snap))
    assert s.u8(CURRENT_VIEW) == {'home_preset78': EDIT_VIEW, 'gs_midi_tempo': GLOBAL_VIEW}[snap]
    before = snapemu.screen(s)
    assert midi_in(s, 0, 9, HOME_CC) == []
    assert s.u8(CURRENT_VIEW) == PLAY_VIEW and changed(before, snapemu.screen(s)) is not None


def test_the_stock_upper_knob_press_opens_the_preset_list_on_the_play_view_only(snapshot):
    """The evidence for CC 9 = 14's gate: the plain Upper Knob press (CC 9 = 40, key 3 pressed and released, ungated) opens the
    preset list (view 8) from the Play view and does nothing visible on the Edit view of home_preset78 (its Input block selected)."""
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    assert midi_in(s, 0, 9, UPPER_PRESS_CC) == [(1, 3, 1), (1, 3, 2)]
    assert s.u8(CURRENT_VIEW) == EDIT_VIEW and changed(before, snapemu.screen(s)) is None
    midi_in(s, 0, 9, HOME_CC)
    before = snapemu.screen(s)
    midi_in(s, 0, 9, UPPER_PRESS_CC)
    assert s.u8(CURRENT_VIEW) == PRESET_LIST_VIEW and changed(before, snapemu.screen(s)) is not None


def test_cc9_14_opens_the_preset_list_on_the_play_view(snapshot):
    s = on(snapshot('home_preset78'))
    midi_in(s, 0, 9, HOME_CC)
    before = snapemu.screen(s)
    assert midi_in(s, 0, 9, LIST_CC) == [(1, 3, 1), (1, 3, 2)]
    assert s.u8(CURRENT_VIEW) == PRESET_LIST_VIEW and changed(before, snapemu.screen(s)) is not None


@pytest.mark.parametrize('snap', ['home_preset78', 'gs_midi_tempo'])
def test_cc9_14_does_nothing_off_the_play_view(snapshot, snap):
    """On the Edit view the Upper Knob's press would act on the selected block, in Global Settings on the page: CC 9 = 14 puts
    nothing there, so no block toggles, nothing goes to the DSP and the screen stays."""
    s = on(snapshot(snap))
    view, before, sent = s.u8(CURRENT_VIEW), snapemu.screen(s), len(s.sent)
    assert midi_in(s, 0, 9, LIST_CC) == []
    assert s.u8(CURRENT_VIEW) == view and changed(before, snapemu.screen(s)) is None and len(s.sent) == sent


def test_cc41_steps_global_settings_sections(snapshot):
    s = on(snapshot('gs_midi_tempo'))
    assert s.u16(MIDI_TEMPO_IDS) == BASE_CHANNEL
    midi_in(s, 0, 41, 65)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (5, 0), 'Displays, as knob4 +1 does'


def test_cc9_42_holds_fs1_and_its_default_hold_shows_nothing_here(snapshot):
    """FS1 held: press, hold (type 5), release. Its Hold defaults to FS6, whose Function defaults to Stomp 6: it toggles the blocks
    on MIDI CC 20, and preset 78 has none, so the screen stays (a finding, not a failure of the path)."""
    s = on(snapshot('home_preset78'))
    before = snapemu.screen(s)
    assert midi_in(s, 0, 9, HOLD_FS1_CC) == [(1, FS1_CODE, 1), (1, FS1_CODE, 5), (1, FS1_CODE, 2)]
    assert s.u8(CURRENT_VIEW) == EDIT_VIEW and changed(before, snapemu.screen(s)) is None


def test_cc9_42_runs_fs1s_hold(snapshot):
    """With FS6's Function at GlobalEQ, the hold long_press.s takes opens Global EQ."""
    s = on(snapshot('home_preset78'))
    s.call(s.sym('mixer_page.s:hxtra_setting_set'), FS6_FUNCTION, GLOBAL_EQ_FUNCTION, steps=snapemu.BIG_STEPS)
    before = snapemu.screen(s)
    midi_in(s, 0, 9, HOLD_FS1_CC)
    assert s.u8(CURRENT_VIEW) == GLOBAL_EQ_VIEW and changed(before, snapemu.screen(s)) is not None


@pytest.mark.parametrize('where', ['edit', 'play', 'global settings'])
def test_cc9_47_to_51_reach_only_long_press(snapshot, where):
    """The audit of key codes 32..36: every class-1 listener of these views (the Edit view's 0x28dc2081 and 0x28dc0d4d, the Play
    view's PAGE handler 0x28dc8618, Global Settings' 0x28dcf1ad, 0x28d95b95 in all) gets the press and does nothing with it; only
    the footswitch handler's lp_event acts (FS6..FS10 at Stomp: the blocks on CC 20..24, none in these presets). No fault, the
    view, the Global Settings page, the screen and FS1's pressed byte stay, and nothing goes to the DSP."""
    s = on(snapshot('gs_midi_tempo' if where == 'global settings' else 'home_preset78'))
    if where == 'play':
        midi_in(s, 0, 9, HOME_CC)
    view, page = s.u8(CURRENT_VIEW), (s.u8(GS + 0xa), s.u8(GS + 0xb))
    assert view == {'edit': EDIT_VIEW, 'play': PLAY_VIEW, 'global settings': GLOBAL_VIEW}[where]
    obj = fs_object(s)
    for fs1 in (0, 1):
        s.u8(obj + PRESSED, fs1)
        for n, cc_value in enumerate(VKEY_CCS):
            before, sent = snapemu.screen(s), len(s.sent)
            assert midi_in(s, 0, 9, cc_value) == [(1, 32 + n, 1)]
            assert (s.u8(CURRENT_VIEW), (s.u8(GS + 0xa), s.u8(GS + 0xb))) == (view, page)
            assert changed(before, snapemu.screen(s)) is None and len(s.sent) == sent
            assert s.u8(obj + PRESSED) == fs1, 'a Panel MIDI key is no footswitch: FS1 stays as it was'


SAVE_VIEW_ID, PRESET_SAVE = 4, 0x28df0470   # the Save Preset view; the stock preset save (0x28df12ac writes the card)


def test_cc9_3_opens_the_save_screen_and_a_second_one_does_not_save(snapshot):
    """On the Save screen the stock key listener 0x28d95b94 takes VIEW + ACTION as the quick save (it calls 0x28df0470), so a
    repeated CC 9 = 3 must be refused there: the first opens view 4, the second leaves the screen and calls no save."""
    s = on(snapshot('home_preset78'))
    s.stub(PRESET_SAVE)
    midi_in(s, 0, 9, 3)
    assert s.u8(CURRENT_VIEW) == SAVE_VIEW_ID and s.calls(PRESET_SAVE) == []
    shown = snapemu.screen(s)
    assert midi_in(s, 0, 9, 3) == []
    assert s.u8(CURRENT_VIEW) == SAVE_VIEW_ID and s.calls(PRESET_SAVE) == [], 'no save'
    assert (snapemu.screen(s) == shown).all()


def test_two_cc9_3_before_the_ui_runs_never_save(snapshot):
    """The race the view guard alone misses: both CCs arrive while the view is still the Edit view, so both chords are queued; the
    first opens view 4 as the UI drains the queue and the second chord, delivered after that, would be the quick save. The
    repeat lockout keeps the second out of the queue; the Save screen opens and 0x28df0470 is never called."""
    s = on(snapshot('home_preset78'))
    s.stub(PRESET_SAVE)
    s.stub(snapemu.MIDI_OUT, lambda m: m.reg('r0', 0))
    s.u32(snapemu.TICK_COUNT, 1000)            # the stock tick: stands still here, as no timer runs
    msg = bytearray(0x10)
    msg[0], msg[4], msg[0xc], msg[0xd], msg[0xe] = 1, 3, 0, 9, 3
    posted = []
    for _ in range(2):                         # each CC, its keys drained and posted; the UI's requests not run yet
        s.call(snapemu.RECEIVE0, 0, s.scratch(bytes(msg)), steps=snapemu.BIG_STEPS)
        posted += snapemu.drain_keys(s)
    assert s.u8(CURRENT_VIEW) == EDIT_VIEW, 'the view has not changed yet: the view guard sees the Edit view twice'
    assert posted == [(1, 5, 1), (1, 6, 1), (1, 5, 2), (1, 6, 2)], 'one chord queued, not two'
    snapemu.settle(s)
    assert s.u8(CURRENT_VIEW) == SAVE_VIEW_ID and s.calls(PRESET_SAVE) == [], 'the Save screen, nothing saved'


def test_a_second_visit_to_the_save_screen_after_the_lockout_opens_it_again(snapshot):
    s = on(snapshot('home_preset78'))
    s.stub(PRESET_SAVE)
    s.u32(snapemu.TICK_COUNT, 1000)
    midi_in(s, 0, 9, 3)
    assert s.u8(CURRENT_VIEW) == SAVE_VIEW_ID
    midi_in(s, 0, 9, VIEW_CC)
    assert s.u8(CURRENT_VIEW) != SAVE_VIEW_ID
    midi_in(s, 0, 9, 3)
    assert s.u8(CURRENT_VIEW) != SAVE_VIEW_ID, 'inside the window: ignored'
    s.u32(snapemu.TICK_COUNT, 1000 + 300_000)
    midi_in(s, 0, 9, 3)
    assert s.u8(CURRENT_VIEW) == SAVE_VIEW_ID and s.calls(PRESET_SAVE) == []
