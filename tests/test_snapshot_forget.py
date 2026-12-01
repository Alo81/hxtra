"""The stock UI code and HXtra's hooks together, run in unicorn from a memory snapshot of the unit (tests/snapemu.py): the two bugs
the unit showed that the module-only emulator could not, HXtra_forget_2 (MIDI Learn's Forget All came back to Ins/Outs) and
HXtra_glearn_1 (a learned setting changed but its slot kept the old value). Skipped without the snapshot forget2_mixer2 (a RAM
run of spike-forget2, 28389ce with HX_MEM_READ, at Global Settings > Mixer page 2; tools/hx_memread.py snapshot), which holds
Line 6's code and data and so never enters the repository; its folder's snapshot.json names the .hxf it ran and symbols.json
HXtra's symbols in it. HX_SNAP_FIXED names an .hxf of a later build to run on the same snapshot (snapemu.overlay)."""
import json
import os
import struct

import pytest

import snapemu
from snapemu import Snap

GS = 0x2812957c                     # the Global Settings view the handlers take; +9 set up, +0xa section, +0xb page
KEY, REQUESTS, DLG_KEYS, DLG = 0x28dcf1ac, 0x28d93db4, 0x28dcc4a8, 0x28128204
PAGE, CHANGED = 0x28dce854, 0x28dceb30
DLG_KIND, REQUEST = 0x28128244, 0x2812d27c
MIXER, INS_OUTS = 9, 0
PRESS_KNOB1 = bytes([1, 0, 0, 0, 1, 0, 0, 0])


@pytest.fixture(scope='module')
def snapdir():
    return snapemu.snapshot_dir('forget2_mixer2')


def load(snapdir, code=None):
    s = Snap(snapdir)
    image = json.load(open(os.path.join(snapdir, 'snapshot.json'))).get('image')
    if not image or not os.path.exists(image):
        pytest.skip('the snapshot\'s .hxf is not here')
    snapemu.card(s, image)
    if code:
        snapemu.overlay(s, image, code)
    return s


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


def test_the_snapshot_is_global_settings_at_mixer_page_2(snapdir):
    s = load(snapdir)
    assert s.u8(0x28128260) == 3, 'the current view: Global Settings'
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb), s.u8(GS + 9)) == (MIXER, 1, 1)


def test_hxtra_forget_2_comes_back_to_ins_outs_because_the_page_paint_rewrites_the_mark(snapdir):
    s, writes = load(snapdir), []
    sym = json.load(open(os.path.join(snapdir, 'symbols.json')))['symbols']
    forget_round_trip(s, writes)
    in_fn = lambda pc, mod, name: 0 <= pc - sym[mod][name] < 0x60       # noqa: E731
    (pc0, at0, v0), (pc1, at1, v1) = writes[:2]
    assert in_fn(pc0, 'usb_monitor.s', 'ml_dlg_open') and (at0, v0) == (0xa, MIXER | 0x40), 'the mark'
    assert pc1 == 0x28dce872 and (at1, v1) == (0xa, MIXER), "the press's page paint: the section again from the top view (+5)"
    assert any(in_fn(pc, 'mixer_page.s', 'mp_enter') and (at, v) == (0xa, INS_OUTS) for pc, at, v in writes[2:])
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (INS_OUTS, 0), 'back at Ins/Outs, as on the unit'
    assert s.u8(DLG_KIND) == 5 and s.u32(REQUEST) == 0


def test_the_emulated_screens_are_the_units(snapdir):
    """The unit's screenshots of the same steps (shots/spike_forget, HX_SNAP_SHOTS), pixel for pixel."""
    shots = os.environ.get('HX_SNAP_SHOTS', 'F:/repos/hxtra-work/shots/spike_forget')
    if not os.path.exists(os.path.join(shots, '03_back.png')):
        pytest.skip('no unit screenshots')
    import numpy as np
    from PIL import Image
    screens = forget_round_trip(load(snapdir), [])
    for name, k in (('01_before', 0), ('02_dialog', 1), ('03_back', 3)):
        unit = np.array(Image.open(os.path.join(shots, name + '.png')).convert('RGB'))
        assert (np.abs(unit.astype(int) - screens[k].astype(int)).max(-1) > 8).sum() == 0, name


def test_a_fixed_build_on_the_same_snapshot_keeps_the_mixer_page():
    fixed = os.environ.get('HX_SNAP_FIXED', 'F:/repos/hxtra-work/SPIKE_fixed_mem.hxf')
    if not os.path.exists(fixed):
        pytest.skip('no HX_SNAP_FIXED image')
    s, writes = load(snapemu.snapshot_dir('forget2_mixer2'), fixed), []
    forget_round_trip(s, writes)
    assert (s.u8(GS + 0xa), s.u8(GS + 0xb)) == (MIXER, 1)
    assert s.u8(DLG_KIND) == 0xff, "mp_enter spent HXtra's kind (7134a73)"
    assert all(v == MIXER for _, at, v in writes if at == 0xa)


def apply_learned(s, sym, keep_panel):
    """Mixer page 1 shown (the stock page paint, as PAGE< leaves it), then HXtra's ml_apply sets its first slot's setting (Output
    Mixer) to On as a learned CC at 127 would. keep_panel False clears um_page's ml_panel, so ml_apply takes its own fallback, the
    dummy view: what HXtra_glearn_1 always passed to CHANGED. -> (the views CHANGED got, the screen)."""
    s.u8(GS + 0xb, 0)
    s.call(PAGE, GS, steps=20_000_000)
    snapemu.screen(s)
    ids = [s.u16(0x28e41430 + 2 * k) for k in range(3)]       # the Mixer section's slot IDs (patch_menu's table for section 9)
    if not keep_panel:
        s.u32(sym['ml_panel'], 0)
    views = []
    s.uc.hook_add(1 << 2, lambda uc, a, n, d: views.append(s.reg('r0')), begin=CHANGED, end=CHANGED)    # UC_HOOK_CODE
    s.call(sym['ml_apply'], ids[0], struct.unpack('<I', struct.pack('<f', 1.0))[0], steps=20_000_000)
    return views, snapemu.screen(s)


def test_hxtra_glearn_1s_dummy_view_leaves_the_old_value_on_screen(snapdir):
    import numpy as np
    sym = json.load(open(os.path.join(snapdir, 'symbols.json')))['symbols']['usb_monitor.s']
    views, fixed = apply_learned(load(snapdir), sym, True)
    assert views == [GS]
    views, dummy = apply_learned(load(snapdir), sym, False)
    assert views == [sym['ml_view']]
    s = load(snapdir)
    apply_learned(s, sym, True)
    s.call(PAGE, GS, steps=20_000_000)
    truth = snapemu.screen(s)                                   # the page painted whole after the change: what it should show
    assert np.array_equal(fixed, truth)
    changed = np.argwhere((dummy != truth).any(-1))
    assert len(changed) and changed[:, 1].max() < 107 and changed[:, 0].min() > 120, \
        "the dummy view's screen differs in the first slot's value only: it still says Off"
