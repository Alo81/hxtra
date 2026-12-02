"""The stock UI code and HXtra's hooks together, run in unicorn from a memory snapshot of the unit (the `snapshot` fixture,
tests/snapemu.py): the two bugs the unit showed that the module-only emulator could not, HXtra_forget_2 (MIDI Learn's Forget All
came back to Ins/Outs) and HXtra_glearn_1 (a learned setting changed but its slot kept the old value), each reproduced on the code
the unit ran (code='ran'), and today's code on the same state.

The snapshot forget2_mixer2 is a RAM run of spike-forget2 (28389ce with HX_MEM_READ) at Global Settings > Mixer page 2; it holds
Line 6's code and data and so never enters the repository, and the tests skip without it. HX_SNAP_SHOTS names the unit's
screenshots of the same steps."""
import os
import struct

import pytest

import setting_ids
import snapemu

SNAP = 'forget2_mixer2'
GS = 0x2812957c                     # the Global Settings view the handlers take; +9 set up, +0xa section, +0xb page
KEY, REQUESTS, DLG_KEYS, DLG = 0x28dcf1ac, 0x28d93db4, 0x28dcc4a8, 0x28128204
PAGE, CHANGED = 0x28dce854, 0x28dceb30
DLG_KIND, REQUEST = 0x28128244, 0x2812d27c
CURRENT_VIEW = 0x28128260
MIXER, INS_OUTS = 9, 0
PRESS_KNOB1 = bytes([1, 0, 0, 0, 1, 0, 0, 0])


def forget_round_trip(s, writes):
    """Knob 1 on Mixer page 2 (the dialog asked for), the UI task's requests (it shows), Knob 1 on it (Cancel), the requests (Global
    Settings back): each in the stock code with HXtra's chains -> the screens after each."""
    import unicorn
    s.uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, lambda uc, acc, a, n, v, d: writes.append((s.reg('pc'), a - GS, v)),
                  begin=GS + 0xa, end=GS + 0xb)
    screens = []
    for fn, args in ((KEY, (s.scratch(PRESS_KNOB1), GS)), (REQUESTS, ()), (DLG_KEYS, (s.scratch(PRESS_KNOB1), DLG)), (REQUESTS, ())):
        s.call(fn, *args, steps=20_000_000)
        screens.append(snapemu.screen(s))
    return screens


@pytest.mark.parametrize('code', ['ran', 'current'])
def test_the_snapshot_is_global_settings_at_mixer_page_2(snapshot, code):
    s = snapshot(SNAP, code)
    assert s.u8(CURRENT_VIEW) == 3, 'the current view: Global Settings'
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb), s.u8(GS + 9)) == (MIXER, 1, 1)
    assert code == 'ran' or not s.merged['lost'], f'module state the overlay could not carry: {s.merged["lost"]}'


def test_hxtra_forget_2_comes_back_to_ins_outs_because_the_page_paint_rewrites_the_mark(snapshot):
    s, writes = snapshot(SNAP, 'ran'), []
    forget_round_trip(s, writes)
    in_fn = lambda pc, name: 0 <= pc - s.sym(name) < 0x60       # noqa: E731
    (pc0, at0, v0), (pc1, at1, v1) = writes[:2]
    assert in_fn(pc0, 'usb_monitor.s:ml_dlg_open') and (at0, v0) == (0xa, MIXER | 0x40), 'the mark'
    assert pc1 == 0x28dce872 and (at1, v1) == (0xa, MIXER), "the press's page paint: the section again from the top view (+5)"
    assert any(in_fn(pc, 'mixer_page.s:mp_enter') and (at, v) == (0xa, INS_OUTS) for pc, at, v in writes[2:])
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (INS_OUTS, 0), 'back at Ins/Outs, as on the unit'
    assert s.u8(DLG_KIND) == 5 and s.u32(REQUEST) == 0


def test_the_emulated_screens_are_the_units(snapshot):
    """The unit's screenshots of the same steps (shots/spike_forget, HX_SNAP_SHOTS), pixel for pixel."""
    shots = os.environ.get('HX_SNAP_SHOTS', 'F:/repos/hxtra-work/shots/spike_forget')
    if not os.path.exists(os.path.join(shots, '03_back.png')):
        pytest.skip('no unit screenshots')
    import numpy as np
    from PIL import Image
    screens = forget_round_trip(snapshot(SNAP, 'ran'), [])
    for name, k in (('01_before', 0), ('02_dialog', 1), ('03_back', 3)):
        unit = np.array(Image.open(os.path.join(shots, name + '.png')).convert('RGB'))
        assert (np.abs(unit.astype(int) - screens[k].astype(int)).max(-1) > 8).sum() == 0, name


def test_todays_code_on_the_same_snapshot_keeps_the_mixer_page(snapshot):
    """7134a73's fix, in whatever the tree holds now: back from the dialog by its kind, still on Mixer page 2."""
    s, writes = snapshot(SNAP), []
    screens = forget_round_trip(s, writes)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (MIXER, 1)
    assert s.u8(DLG_KIND) == 0xff, "mp_enter spent HXtra's kind (7134a73)"
    assert all(v == MIXER for _, at, v in writes if at == 0xa)
    assert (screens[1] != screens[0]).any() and (screens[3] == screens[0]).all(), 'the dialog shown, then the page as it was'


def apply_learned(s, keep_panel):
    """Mixer page 1 shown (the stock page paint, as PAGE< leaves it), then HXtra's ml_apply sets its first slot's setting (Output
    Mixer) to On as a learned CC at 127 would. keep_panel False clears um_page's ml_panel, so ml_apply takes its own fallback, the
    dummy view: what HXtra_glearn_1 always passed to CHANGED. -> (the views CHANGED got, the screen)."""
    s.u8(GS + 0xb, 0)
    s.call(PAGE, GS, steps=20_000_000)
    snapemu.screen(s)
    names = setting_ids.by_name()                               # the Mixer section's page-1 slot IDs (its table in the cave moves as the
    ids = [names[n] for n in ('io_mixer.on', 'input_mixer.on', 'output_mixer.cc')]      # cave grows, so not read from a fixed address)
    if not keep_panel:
        s.u32(s.sym('usb_monitor.s:ml_panel'), 0)
    views = []
    s.uc.hook_add(1 << 2, lambda uc, a, n, d: views.append(s.reg('r0')), begin=CHANGED, end=CHANGED)    # UC_HOOK_CODE
    s.call(s.sym('usb_monitor.s:ml_apply'), ids[0], struct.unpack('<I', struct.pack('<f', 1.0))[0], steps=20_000_000)
    return views, snapemu.screen(s)


def test_hxtra_glearn_1s_dummy_view_leaves_the_old_value_on_screen(snapshot):
    import numpy as np
    views, fixed = apply_learned(snapshot(SNAP, 'ran'), True)
    assert views == [GS]
    s = snapshot(SNAP, 'ran')
    views, dummy = apply_learned(s, False)
    assert views == [s.sym('usb_monitor.s:ml_view')]
    s = snapshot(SNAP, 'ran')
    apply_learned(s, True)
    s.call(PAGE, GS, steps=20_000_000)
    truth = snapemu.screen(s)                                   # the page painted whole after the change: what it should show
    assert np.array_equal(fixed, truth)
    changed = np.argwhere((dummy != truth).any(-1))
    assert len(changed) and changed[:, 1].max() < 107 and changed[:, 0].min() > 120, \
        "the dummy view's screen differs in the first slot's value only: it still says Off"


def test_todays_ml_apply_repaints_the_learned_slot(snapshot):
    import numpy as np
    s = snapshot(SNAP)
    views, after = apply_learned(s, True)
    assert views == [GS]
    s.call(PAGE, GS, steps=20_000_000)
    assert np.array_equal(after, snapemu.screen(s)), 'the slot shows the new value, as a whole repaint does'
