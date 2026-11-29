"""The Output Mixer (HX_IO_MIX): src/sharc/io_mix.asm in ssim, after usb_monitor.asm and main_send.asm as tools/patch_usbmon.py
builds them: each jack channel a mix of bus A (the Main writer's input) and bus B (the Send writer's), written by the phones' writer
after its ch 1, while the Mixer bit of the mode word is on; the Volume knob's levels as io_mix.asm describes."""
import re
import struct

import pytest

import patch_usbmon as pu
import sasm
import ssim

MAIN_PTR, SEND_PTR, PHONES_PTR = 0x6f00, 0x6f01, 0x6f02
MAIN, SEND, PHONES, CTX, USB = 0x7100, 0x7000, 0x7200, 0x6100, 0x7300
IN_MAIN, IN_SEND, IN_PHONES = 0x6000, 0x60c0, 0x6040
WRITERS = {'ORIG_2AA8': (0x90100, MAIN), 'ORIG_2AAB': (0x90200, PHONES), 'ORIG_2AAA': (0x90600, SEND)}
CTRL, USB_OUT, GAIN, SEEN80 = 0x90300, 0x90400, 0x90500, 0x6e00
MAIN_GAIN, PHONES_GAIN, CODE = 0x6200, 0x6210, 0x5000
TRIM_SEEN = 0x6e10                        # the stand-in control function notes the value it got
SAVED = (0, 1, 2, 3, 4, 0x14, 0x15)       # R0..R4, I4, I5: as tests/test_main_send.py


def f2u(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


def u2f(u):
    return struct.unpack('<f', struct.pack('<I', u))[0]


def fix31(x):
    return max(-2 ** 31, min(2 ** 31 - 1, round(x * 2 ** 31))) & 0xffffffff


def unfix(u):
    return (u - (1 << 32) if u >> 31 else u) / 2 ** 31


def stand_in(addr, out):
    """A jack writer: its 16 input samples at out + ch, stride 2, FIX by 31 (no clip: the tests stay under full scale)."""
    return f"""
.section pm {addr:#x}
    R5 = DM(0, I0);
    R6 = {out:#x};
    R6 = R6 + R5;
    I6 = R6;
    M6 = 2;
    R13 = 31;
    LCNTR = 16, DO w{addr:x} UNTIL LCE;
      F7 = DM(I1, 1);
      R8 = FIX F7 BY R13;
w{addr:x}: DM(I6, M6) = R8;
    RTS;
"""


def build(spec):
    src = pu.dsp_asm(0xe7a00, 0xe5000, {pu.MIX_FLAG: spec})
    subs = [(k, a) for k, (a, _) in WRITERS.items()] + [('SEND_BUF', SEND_PTR), ('ORIG_CTRL_80', CTRL), ('MAIN_BUF', MAIN_PTR),
                                                         ('PHONES_BUF', PHONES_PTR), ('ORIG_2AAC', USB_OUT), ('ORIG_80', GAIN)]
    for k, v in subs:
        src, n = re.subn(r'(\.equ %s,\s*)0x[0-9a-fA-F]+' % k, r'\g<1>%#x' % v, src)
        assert n == 1, k
    ret = '    I12 = DM(M7, I6);\n    JUMP (M14, I12) (DB);\n    NOP;\n    RFRAME;'
    assert ret in src
    src = src.replace(ret, '    RTS;')     # the C return needs the caller's frame (as tests/test_gate.py)
    src += ''.join(stand_in(a, out) for a, out in WRITERS.values())
    src += f"""
.section pm {CTRL:#x}
    I4 = R8;
    R0 = DM(0, I4);
    DM({TRIM_SEEN:#x}) = R0;
    RTS;
.section pm {GAIN:#x}
    DM({SEEN80:#x}) = I0;
    DM({SEEN80 + 1:#x}) = I2;
    RTS;
.section pm {USB_OUT:#x}
    RTS;
"""
    secs, syms = sasm.assemble(src, 'io_mix_test')
    s = ssim.Sim()
    s.load(secs)
    for ptr, buf in ((MAIN_PTR, MAIN), (SEND_PTR, SEND), (PHONES_PTR, PHONES)):
        s.wr(ptr, buf)
    return s, syms


def send_code(s, syms, mode, mix, trim=-6.0):
    """Path A Out's code as the M4 sends it: trim + 1000 * (mode + 1 + 16 * Mixer), through the gain's control function."""
    s.wr(CODE, f2u(trim + 1000 * (mode + 1 + 16 * mix)))
    s.u[4], s.u[8], s.u[12] = 1, CODE, 0x6300
    s.call(syms['X_CTRL'])


def call(s, syms, entry, ch, inp):
    s.wr(CTX + ch, ch)
    s.u[0x10], s.u[0x11] = CTX + ch, inp
    for r in SAVED:
        s.u[r] = 0x200 + r
    s.call(syms[entry])
    assert s.u[0x10] == CTX + ch and s.u[0x11] == inp, 'I0 and I1 back as they came'
    assert [s.u[r] for r in SAVED] == [0x200 + r for r in SAVED], 'the registers it uses come back'


def gain(s, syms, state, target, out):
    s.wr(state, f2u(target))
    s.u[0x10], s.u[0x12] = state, out
    s.call(syms['ENTRY_80'])


def put(s, base, samples):
    for ch in (0, 1):
        for k in range(16):
            s.wr(base + 16 * ch + k, f2u(samples[ch][k]))


def block(dsp, a, b, phones=None, main_level=1.0, phones_level=1.0, phones_found=True, mix=1, mode=0):
    """One block in the graph's order: Main's gain, Main's writer (ch 0, 1), the Send writer, the phones' gain, the phones' writer.
    a is bus A as (L, R), b bus B as (L, R). Returns {jack: (L, R)} of what the jacks got, as floats."""
    s, syms = dsp
    send_code(s, syms, mode, mix)
    phones = phones or ([0.0] * 16, [0.0] * 16)
    put(s, IN_MAIN, (a[1], a[0]))           # Main's ch 1 is L
    put(s, IN_SEND, b)
    put(s, IN_PHONES, phones)
    gain(s, syms, MAIN_GAIN, main_level, IN_MAIN)
    for ch in (0, 1):
        call(s, syms, 'ENTRY_2AA8', ch, IN_MAIN + 16 * ch)
    for ch in (0, 1):
        call(s, syms, 'ENTRY_2AAA', ch, IN_SEND + 16 * ch)
    gain(s, syms, PHONES_GAIN, phones_level, IN_PHONES + 16 if phones_found else 0x6abc)
    for ch in (0, 1):
        call(s, syms, 'ENTRY_2AAB', ch, IN_PHONES + 16 * ch)
    side = lambda base, ch: [round(unfix(s.rd(base + ch + 2 * k)), 5) for k in range(16)]
    return {'main': (side(MAIN, 1), side(MAIN, 0)), 'send': (side(SEND, 0), side(SEND, 1)),
            'phones': (side(PHONES, 0), side(PHONES, 1))}


AL, AR = [0.25] * 16, [k / 64 for k in range(16)]
BL, BR = [-0.125] * 16, [0.5 - k / 64 for k in range(16)]
SWAP = 'main_l=a_r;main_r=a_l;send_l=a_l,b_l;send_r=a_r,b_r;phones_l=b_l;phones_r=b_r'


def near(got, want):
    return got == pytest.approx([round(x, 5) for x in want], abs=2e-5)


def test_mixer_off_leaves_every_jack_stock():
    out = block(build(SWAP), (AL, AR), (BL, BR), mix=0)
    assert near(out['main'][0], AL) and near(out['main'][1], AR)
    assert near(out['send'][0], BL) and near(out['send'][1], BR)


def test_rows_mix_the_buses():
    dsp = build(SWAP)
    block(dsp, (AL, AR), (BL, BR))          # the first block ramps from 0
    out = block(dsp, (AL, AR), (BL, BR))
    assert near(out['main'][0], AR) and near(out['main'][1], AL)
    assert near(out['send'][0], [x + y for x, y in zip(AL, BL)]) and near(out['send'][1], [x + y for x, y in zip(AR, BR)])
    assert near(out['phones'][0], BL) and near(out['phones'][1], BR)


def test_a_jack_with_no_row_stays_stock():
    dsp = build('send_l=a_l:-6')
    block(dsp, (AL, AR), (BL, BR))
    out = block(dsp, (AL, AR), (BL, BR))
    assert near(out['main'][0], AL) and near(out['main'][1], AR)
    assert near(out['send'][0], [x * 10 ** (-6 / 20) for x in AL]) and near(out['send'][1], BR)


def test_the_first_block_ramps_from_silence():
    out = block(build('main_l=a_l'), (AL, AR), (BL, BR))
    assert near(out['main'][0], [0.25 * (k + 1) / 16 for k in range(16)])


def test_bus_b_on_main_follows_the_knob():
    dsp = build('main_l=b_l')
    block(dsp, (AL, AR), (BL, BR), main_level=0.5)
    out = block(dsp, (AL, AR), (BL, BR), main_level=0.5)
    assert near(out['main'][0], [x * 0.5 for x in BL])


def test_the_phones_take_their_level_with_main_s_taken_out_of_a():
    dsp = build('phones_l=a_l;phones_r=b_r')
    block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    out = block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    assert near(out['phones'][0], [x * 0.5 for x in AL])          # A has Main's 0.5 in it: 0.25 / 0.5
    assert near(out['phones'][1], [x * 0.25 for x in BR])


def test_the_phones_stay_stock_when_their_level_is_not_found():
    dsp = build('phones_l=b_l;phones_r=b_r')
    ph = ([0.375] * 16, [-0.375] * 16)
    block(dsp, (AL, AR), (BL, BR), phones=ph, phones_found=False)
    out = block(dsp, (AL, AR), (BL, BR), phones=ph, phones_found=False)
    assert near(out['phones'][0], ph[0]) and near(out['phones'][1], ph[1])


def test_the_mode_and_trim_go_on_without_the_mixer_bit():
    s, syms = build('1')
    send_code(s, syms, 3, 1, trim=-6.0)
    assert s.rd(syms['X_ON']) == 1 and s.rd(syms['USB_MODE']) == 3
    assert u2f(s.rd(TRIM_SEEN)) == pytest.approx(-6.0, abs=1e-3)
    send_code(s, syms, 1, 0, trim=12.5)
    assert s.rd(syms['X_ON']) == 0 and s.rd(syms['USB_MODE']) == 1
    assert u2f(s.rd(TRIM_SEEN)) == pytest.approx(12.5, abs=1e-3)


def test_a_plain_level_goes_on_as_it_came():
    s, syms = build('1')
    s.wr(syms['X_ON'], 1)
    s.wr(CODE, f2u(-3.0))
    s.u[4], s.u[8], s.u[12] = 1, CODE, 0x6300
    s.call(syms['X_CTRL'])
    assert u2f(s.rd(TRIM_SEEN)) == -3.0 and s.rd(syms['X_ON']) == 1


def test_a_full_mix_clips_as_the_writers_do():
    dsp = build('main_l=a_l,b_l:+6')
    loud = ([0.9] * 16, [0.0] * 16)
    block(dsp, loud, loud)
    out = block(dsp, loud, loud)
    assert all(x == pytest.approx(0.99999988, abs=1e-6) for x in out['main'][0])


def test_the_spec_is_checked():
    assert pu.mix_rows({}) is None and pu.mix_rows({pu.MIX_FLAG: '1'}) == {}
    assert pu.mix_rows({pu.MIX_FLAG: 'send_l=a_l:-6, b_l'})['send_l'] == pytest.approx((10 ** (-6 / 20), 0, 1, 0))
    for bad in ('main=a_l', 'main_l=c_l', 'main_l=a_l:loud', 'main_l=a_l;main_l=a_r', 'main_l=a_l:+13'):
        with pytest.raises(SystemExit):
            pu.mix_rows({pu.MIX_FLAG: bad})


def test_without_the_mixer_the_code_is_as_before():
    plain = pu.dsp_asm(0xe7a00, 0xe5000, {})
    assert 'X_MIX' not in plain and 'CALL X_' not in plain.replace('//MIX    CALL X_', '')


def set_level(s, syms, code):
    """A level code as the M4 sends it, on USB Input Trim through the gain's control function; the gain must not see it."""
    s.wr(TRIM_SEEN, 0xdead)
    s.wr(CODE, f2u(code))
    s.u[4], s.u[8], s.u[12], s.u[3] = 1, CODE, 0x6300, 0x1234
    s.call(syms['X_CTRL'])
    assert s.rd(TRIM_SEEN) == 0xdead and s.u[3] == 0x1234


def row_levels(s, syms, dest):
    base = syms['X_ROWS'] + 10 * pu.MIX_DESTS.index(dest) + 6
    return [u2f(s.rd(base + k)) for k in range(4)]


def test_with_no_rows_the_mixer_routes_as_stock():
    dsp = build('1')
    block(dsp, (AL, AR), (BL, BR))
    out = block(dsp, (AL, AR), (BL, BR))
    assert near(out['main'][0], AL) and near(out['main'][1], AR)
    assert near(out['send'][0], BL) and near(out['send'][1], BR)
    assert near(out['phones'][0], AL) and near(out['phones'][1], AR)


def test_a_level_code_sets_one_level():
    s, syms = build('1')
    for db in (-60, -6, 0, 12):
        set_level(s, syms, pu.level_code('send_l', 'a_r', db))
        assert row_levels(s, syms, "send_l") == pytest.approx([0, 10 ** (db / 20), 1, 0], rel=1e-3)
    set_level(s, syms, pu.level_code('send_l', 'b_l', None))
    assert row_levels(s, syms, 'send_l')[2] == 0.0
    assert row_levels(s, syms, 'main_l') == [1, 0, 0, 0] and row_levels(s, syms, 'phones_r') == [0, 1, 0, 0]


def test_every_crosspoint_has_its_own_code():
    codes = {pu.level_code(d, src, 0) for d in pu.MIX_DESTS for src in pu.MIX_SOURCES}
    assert len(codes) == 24 and max(codes) < 2 ** 24 and pu.phones_code(True) not in codes
    for bad in (-61, 13, 0.5):
        with pytest.raises(ValueError):
            pu.level_code('main_l', 'a_l', bad)


def test_merged_paths_reach_every_jack_at_run_time():
    # paths A and B merged before the Output: all on bus A, sent to Main, the Send and the phones at once
    dsp = build('1')
    s, syms = dsp
    for d in pu.MIX_DESTS:
        side = d.split('_')[1]
        for src in pu.MIX_SOURCES:
            set_level(s, syms, pu.level_code(d, src, 0 if src == 'a_' + side else None))
    block(dsp, (AL, AR), ([0.0] * 16, [0.0] * 16))
    out = block(dsp, (AL, AR), ([0.0] * 16, [0.0] * 16))
    for jack in ('main', 'send', 'phones'):
        assert near(out[jack][0], AL) and near(out[jack][1], AR)


def test_the_knob_turns_every_jack():
    dsp = build('main_l=b_l;send_l=b_l,a_l;phones_l=b_l')
    s, syms = dsp
    set_level(s, syms, pu.phones_code(True))
    block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    out = block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    assert near(out['main'][0], [x * 0.5 for x in BL])
    assert near(out['send'][0], [a + 0.5 * b for a, b in zip(AL, BL)])      # A has the knob in it already
    assert near(out['phones'][0], [x * 0.5 for x in BL])                    # on the knob: the Headphones level not used


def test_the_phones_mode_goes_back_to_their_own_level():
    dsp = build('phones_l=b_l')
    s, syms = dsp
    set_level(s, syms, pu.phones_code(True))
    set_level(s, syms, pu.phones_code(False))
    block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    out = block(dsp, (AL, AR), (BL, BR), main_level=0.5, phones_level=0.25)
    assert near(out['phones'][0], [x * 0.25 for x in BL])


def test_a_level_code_leaves_the_mode_and_the_mixer_bit():
    s, syms = build('1')
    send_code(s, syms, 3, 1)
    set_level(s, syms, pu.level_code('main_l', 'a_l', -6))
    assert s.rd(syms['X_ON']) == 1 and s.rd(syms['USB_MODE']) == 3
