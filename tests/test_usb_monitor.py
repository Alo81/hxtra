"""tools/features/usb_monitor.py and src/m4/usb_monitor.s: the handlers in unicorn (path A's Main sent as Send while the setting says
Send/USB or USB Only, everything else untouched; the setting sent after path A's destination inside USB Input Trim; a turn
or a reset sending path A again only when the destination or the mode changes), the firmware it builds (its setting in
Ins/Outs, the virtual setting, the hooks), and the stock facts the trim rests on (USB In 1/2 Trim is I/O setting 0x99, read from
the I/O store as the stock setters send it)."""
import struct

import pytest

import features
import setting_ids
from features import usb_monitor as um
from features import output_mixer as om
from features import input_mixer as im
import patch_usbmon as usbmon
import patch_menu as pm
from firmware import assert_virtual, branch_target, built, built_e0, reader, stock_e0
from test_hxtra import page_table
from test_virtual_settings import MEMCPY, MUTEX_LOCK, MUTEX_UNLOCK, stock_m4

MODS = features.load()
IDS = setting_ids.by_name()
ID = IDS['usb_monitor.path_a']
MOD = 0x28e60000
GET_VALUE = 0x28e1f844
STOCK = 0x28e70000                          # stands in for the moved prologue of 0x28df5760
ENGINE, SET_OUTPUT = 0x28d92a98, 0x28e03c68
PARAM_FIND, PARAM_SEND = 0x28df35a0, 0x28df35e8
APP_CHECK = 0x28dffeb8                      # 0x28df5760's own first check of the app
TRIM_NAME, TRIM_ID, TRIM_TYPE = 4209, 0x99, 1       # usbInGain0_1, USB In 1/2 Trim, a stand-in for its store's type
IO_FIRST, IO_LAST = 0x96, 0xa4              # the I/O settings, which GET_VALUE reads from the I/O store
IO_STORE, IO_RECORD = 0x2845e98c, 0x2c      # their records: the type byte at +4, the value at +8, the app parameter's handle at +0x1c
IO_LABELS, IO_KEYS = 0x28e252f4, 0x28e3ec68     # by ID - IO_FIRST: their labels (char[27]) and app parameters (i32 string indices)
DATA = 0x30000000                           # a context and an app for um_send to read
CTX, APP, PCTX, INST, HANDLE = DATA, DATA + 0x100, DATA + 0x2000, 0x7777, 0x5150
MAIN, SEND = 1, 6
SEND_USB, USB_ONLY, MAIN_SEND = 1, 2, 3
_code = {}


def io_record(pid):
    return IO_STORE + IO_RECORD * (pid - IO_FIRST)


class Monitor:
    """usb_monitor.s in tests/m4emu.py's M4: GET_VALUE answers self.value (None: unset) for the setting, and an I/O setting from its
    record in the I/O store, as the stock getter does; self.trim is USB In 1/2 Trim's record (None: GET_VALUE fails); the stock
    send, ENGINE and SET_OUTPUT logged."""

    def __init__(self, m4emu):
        if 'um' not in _code:
            _code['um'] = m4emu.assemble('src/m4/usb_monitor.s', MODS, IDS)
        code, self.sym = _code['um']
        self.m = m4emu.M4(code, MOD)
        self.value, self.trim = None, -12.5
        self.m.stub(GET_VALUE, self.get_value)
        self.events, self.app_ok = [], True
        self.m.stub(STOCK, self.stock)
        self.m.stub(APP_CHECK, self.check)
        self.m.stub(ENGINE, lambda m: m.reg('r0', 0x2844adcc))
        self.m.stub(SET_OUTPUT)
        self.has_param, self.modes = True, []
        self.m.stub(PARAM_FIND, self.find)
        self.m.stub(PARAM_SEND, self.param)
        self.m.map(DATA, 0x4000)
        self.m.u32(CTX + 0xc, PCTX - 4)
        self.m.u32(APP + 0xac8, INST)

    def stock(self, m):
        self.events.append('destination')
        m.reg('r0', 0x55)

    def check(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (CTX, APP), "the stock send's own check, of its ctx and app"
        m.reg('r0', 0 if self.app_ok else -3)

    def find(self, m):
        assert (m.reg('r0'), m.reg('r1'), m.reg('r2')) == (PCTX, INST, TRIM_NAME), 'USB Input Trim, usbInGain0_1'
        if self.has_param:
            m.u32(m.reg('r3'), HANDLE)
        m.reg('r0', 0 if self.has_param else -3)

    def param(self, m):
        assert (m.reg('r0'), m.reg('r1'), m.reg('r2')) == (PCTX, INST, HANDLE)
        kind, value = struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))
        code = round(value / 1000)
        self.modes.append((kind, code - 1, value - 1000 * code))
        self.events.append('mode')

    @property
    def trim(self):
        return self._trim

    @trim.setter
    def trim(self, value):
        self._trim = value
        self.m.write(io_record(TRIM_ID) + 4, struct.pack('<B3xf', TRIM_TYPE, value or 0.0))

    def get_value(self, m):
        pid, out = m.reg('r0'), m.reg('r1')
        if pid != ID:
            assert IO_FIRST <= pid <= IO_LAST, f'GET_VALUE({pid:#x}): not an I/O setting'
            if self.trim is None:
                m.reg('r0', -3)
                return
            m.u8(out, m.read(io_record(pid) + 4, 1)[0])     # the type byte alone, as the stock getter stores it
            m.write(out + 4, m.read(io_record(pid) + 8, 4))
            m.reg('r0', 0)
            return
        if self.value is None:
            m.reg('r0', -1)
        else:
            m.write(m.reg('r1'), struct.pack('<II', 2, self.value))
            m.reg('r0', 0)

    def send(self, ctx, app, path, value):
        """um_send as the owned 0x28df5760 -> (ctx, app, path, value) that reached the stock function."""
        before = len(self.m.calls(STOCK))
        self.m.reg('r12', STOCK | 1)
        assert self.m.call(MOD + self.sym['um_send'], ctx, app, path, value) == 0x55, 'the stock send\'s result'
        got = self.m.calls(STOCK)[before:]
        assert len(got) == 1
        return tuple(got[0])

    def apply(self, sym, *args):
        """The SET_OUTPUT calls (engine, position, value) a handler made."""
        before = len(self.m.calls(SET_OUTPUT))
        self.m.call(MOD + self.sym[sym], *args)
        return [tuple(r[:3]) for r in self.m.calls(SET_OUTPUT)[before:]]


@pytest.fixture
def mon(m4emu):
    return Monitor(m4emu)


def test_feature_setting():
    s, = um.SETTINGS
    assert um.FLAG == 'HX_USB_MONITOR' and um.MENU == 'Ins/Outs'
    assert pm.STOCK_CATEGORIES['Ins/Outs'] == (0, 0x28e3b55c)
    assert s.values == (b'Main L/R', b'Send/USB', b'USB Only', b'Main+Snd') and s.default == 0 and um.WEB == 'dsp'
    assert all(len(v) <= 8 for v in s.values)
    assert (ID, 112, 0, 2) in [(v, c, b, n) for v, c, b, n, who, _ in setting_ids.VIRTUAL if who == 'usb_monitor.path_a']


@pytest.mark.parametrize('value, sent', [(None, MAIN), (0, MAIN), (SEND_USB, SEND), (USB_ONLY, SEND), (MAIN_SEND, MAIN)])
def test_path_a_main_follows_the_setting(mon, value, sent):
    mon.value = value
    assert mon.send(CTX, APP, 0, MAIN) == (CTX, APP, 0, sent)


@pytest.mark.parametrize('path, dest', [(0, 0), (0, SEND), (1, 0), (1, MAIN), (1, SEND)])
def test_everything_else_goes_through(mon, path, dest):
    mon.value = 1
    assert mon.send(CTX, APP, path, dest) == (CTX, APP, path, dest)


@pytest.mark.parametrize('value', [None, 0, SEND_USB, USB_ONLY, MAIN_SEND])
def test_the_mode_follows_path_a(mon, value):
    mon.value = value
    mon.send(CTX, APP, 0, MAIN)
    assert mon.modes == [(TRIM_TYPE, value or 0, -12.5)], 'the setting inside the trim, after the destination'


def test_an_unset_trim_goes_as_0_db(mon):
    mon.value, mon.trim = USB_ONLY, None
    mon.send(CTX, APP, 0, MAIN)
    assert mon.modes == [(0, USB_ONLY, 0.0)]


@pytest.mark.parametrize('trim', [-60.0, 0.0, 18.0])
def test_the_trim_rides_along(mon, trim):
    mon.value, mon.trim = SEND_USB, trim
    mon.send(CTX, APP, 0, MAIN)
    assert mon.modes == [(TRIM_TYPE, SEND_USB, trim)], 'the trim the DSP hands on after taking the mode out'


@pytest.mark.parametrize('path, dest', [(1, 0), (1, SEND)])
def test_path_b_sends_no_mode(mon, path, dest):
    mon.value = USB_ONLY
    mon.send(CTX, APP, path, dest)
    assert mon.modes == []


@pytest.mark.parametrize('value, order', [(None, ['destination', 'mode']), (0, ['destination', 'mode']),
                                          (SEND_USB, ['mode', 'destination']), (USB_ONLY, ['mode', 'destination']),
                                          (MAIN_SEND, ['mode', 'destination'])])
def test_the_mode_goes_first_unless_it_is_main_l_r(mon, value, order):
    """Into Send/USB, USB Only or Main+Snd the DSP has the mode before path A reaches the Send; back to Main L/R path A has left
    the Send before the mode changes: the Send never plays path A in the other mode (a burst at full level on the unit, #226)."""
    mon.value = value
    mon.send(CTX, APP, 0, MAIN)
    assert mon.events == order and len(mon.modes) == 1


def test_no_mode_for_an_app_the_stock_send_refuses(mon):
    mon.value = USB_ONLY
    mon.app_ok = False
    mon.m.stub(STOCK, lambda m: m.reg('r0', -3))
    mon.m.reg('r12', STOCK | 1)
    assert mon.m.call(MOD + mon.sym['um_send'], CTX, APP, 0, MAIN) == (-3) & 0xffffffff
    assert mon.modes == [] and not mon.m.calls(PARAM_FIND), "the app is not read when the stock send's own check fails"


def test_no_mode_after_a_failed_send_to_main_l_r(mon):
    mon.value = 0
    mon.m.stub(STOCK, lambda m: m.reg('r0', -3))
    mon.m.reg('r12', STOCK | 1)
    assert mon.m.call(MOD + mon.sym['um_send'], CTX, APP, 0, MAIN) == (-3) & 0xffffffff
    assert mon.modes == [], 'the stock send gave up: so does the mode'


def test_no_mode_without_the_trim_parameter(mon):
    mon.value = USB_ONLY
    mon.has_param = False
    assert mon.send(CTX, APP, 0, MAIN)[3] == SEND
    assert mon.modes == []


def test_send_usb_to_usb_only_sends_again(mon):
    mon.value = SEND_USB
    mon.send(CTX, APP, 0, MAIN)
    mon.value = USB_ONLY
    assert mon.apply('um_changed', 0x3333, ID) == [(0x2844adcc, 9, MAIN)], 'same destination, another mode'
    mon.send(CTX, APP, 0, MAIN)
    assert mon.modes[-1][1] == USB_ONLY
    assert mon.apply('um_page', 0x3333) == []


def test_main_to_main_send_sends_again(mon):
    mon.value = 0
    mon.send(CTX, APP, 0, MAIN)
    mon.value = MAIN_SEND
    assert mon.apply('um_changed', 0x3333, ID) == [(0x2844adcc, 9, MAIN)], 'same destination, another mode'
    assert mon.send(CTX, APP, 0, MAIN)[3] == MAIN
    assert mon.modes[-1][1] == MAIN_SEND


def test_a_turn_sends_path_a_again(mon):
    mon.value = 0
    mon.send(CTX, APP, 0, MAIN)
    mon.value = 1
    assert mon.apply('um_changed', 0x3333, ID) == [(0x2844adcc, 9, MAIN)]
    assert mon.send(CTX, APP, 0, MAIN)[3] == SEND


def test_other_settings_are_ignored(mon):
    mon.send(CTX, APP, 0, MAIN)
    mon.value = 1
    assert mon.apply('um_changed', 0x3333, ID + 1) == []
    assert mon.apply('um_changed', 0x3333, 0x10) == []


def test_a_reset_comes_through_the_page_repaint(mon):
    mon.value = 1
    mon.send(CTX, APP, 0, MAIN)
    mon.value = 0
    assert mon.apply('um_page', 0x3333) == [(0x2844adcc, 9, MAIN)]
    mon.send(CTX, APP, 0, MAIN)                                # where the stock API's call ends on the unit
    assert mon.apply('um_page', 0x3333) == []


def test_nothing_is_sent_when_it_already_matches(mon):
    mon.value = 1
    mon.send(CTX, APP, 0, MAIN)
    assert mon.apply('um_page', 0x3333) == []
    assert mon.apply('um_changed', 0x3333, ID) == []


@pytest.mark.parametrize('first', [None, 0])
def test_nothing_is_sent_while_path_a_is_off_or_unsent(mon, first):
    if first is not None:
        mon.send(CTX, APP, 0, first)
    mon.value = 1
    assert mon.apply('um_changed', 0x3333, ID) == []
    assert mon.apply('um_page', 0x3333) == []


def test_off_unless_asked_for():
    assert um not in features.enabled(MODS, {})
    assert um in features.enabled(MODS, {'HX_USB_MONITOR': '1'})


@pytest.mark.firmware
def test_firmware():
    read, on = built({'HX_USB_MONITOR': '1'}, MODS)
    assert 'usb_monitor' in on
    assert read(um.SEND_FN, 4) != um.SEND_FN_STOCK, 'the send goes to the handler'
    for fn, stock in ((um.CHANGED, um.CHANGED_STOCK), (um.PAGE, um.PAGE_STOCK)):
        assert read(fn, 4) != stock, f'{fn:#x} is chained'
        assert branch_target(fn, read(fn, 4)) > fn, f'{fn:#x} branches to its chain'
    assert_virtual(built_e0({'HX_USB_MONITOR': '1'}, MODS), um, um.SETTINGS[0])


@pytest.mark.firmware
def test_ins_outs_last_empty_slot_holds_the_setting():
    read, _ = built({'HX_USB_MONITOR': '1'}, MODS)
    stock_ids = (0x1f, 0x5e, 2, 3, 0x9a, 0x99, 0x9e, 0x9c)
    for site in pm.SITES:
        table = page_table(read, 0, site)
        assert struct.unpack('<9H', read(table, 18)) == (*stock_ids, ID), site
    pages = struct.unpack('<I', read(pm.ARRAYS['pages'][1][0], 4))[0]
    assert read(pages, 4) == struct.pack('<I', 3), 'Ins/Outs keeps its three pages'


# the stock facts the trim rests on

LABEL, STEP = 0x28d97634, 0x28e20158       # (ID, dst, n): a setting's label; (ID, delta, how): a Global Settings knob's turn
STEP_SET, SET, RESET = setting_ids.SETTERS  # (ctx, ID, &{type, value}, how): the step's, other code's; (ctx, ID, how): a click's
MEMSET, APP_INSTANCE, CHANGE_MESSAGE = 0x28e24b78, 0x28df3550, 0x28e04ea8   # stubs: (dst, byte, n); (ctx, 0); (0, ID, &value)
OUT, DST, SCTX = 0x28f10000, 0x28f10100, 0x28f10200


def stock_code(m4emu):
    """The stock Entry 0's code in unicorn, the mutex and memcpy as stubs."""
    m = stock_m4(m4emu)
    for fn in (MUTEX_LOCK, MUTEX_UNLOCK):
        m.stub(fn)
    m.stub(MEMCPY, lambda m: m.write(m.reg('r0'), m.read(m.reg('r1'), m.reg('r2'))))
    return m


@pytest.mark.firmware
def test_trim_id_is_usb_in_1_2_trim(m4emu):
    """TRIM_ID is USB In 1/2 Trim, and its app parameter is the one um_mode sends: the long-label function takes an I/O setting's
    label from IO_LABELS (shown 'USB In 1/2' over 'Trim'), and IO_KEYS gives usbInGain0_1 (string 4209, tests/test_usbmon.py) for
    it. ID 3, which um_mode read before, is Send/Return R in the main store."""
    read = reader(stock_e0())
    assert read(IO_LABELS + pm.NAME_LEN * (TRIM_ID - IO_FIRST), pm.NAME_LEN).split(b'\0')[0] == b'Trim\nUSB In 1/2'
    assert struct.unpack('<i', read(IO_KEYS + 4 * (TRIM_ID - IO_FIRST), 4)) == (TRIM_NAME,)
    m = stock_code(m4emu)
    for pid, label in ((TRIM_ID, b'Trim\nUSB In 1/2'), (3, b'Return R\nSend/')):
        m.write(DST, b'\0' * pm.NAME_LEN)
        assert m.call(LABEL, pid, DST, pm.NAME_LEN) == 0
        assert m.read(DST, pm.NAME_LEN).split(b'\0')[0] == label, hex(pid)


@pytest.mark.firmware
def test_get_value_reads_the_io_settings_from_the_io_store(m4emu):
    """The stock GET_VALUE takes IDs IO_FIRST..IO_LAST from their records in the I/O store, as Monitor's stub does: the type byte at
    +4 into out (that byte alone) and the value at +8 into out + 4. The IDs either side of the range have no value."""
    m = stock_code(m4emu)
    for pid in range(IO_FIRST, IO_LAST + 1):
        m.write(io_record(pid) + 4, struct.pack('<B3xI', pid - IO_FIRST + 1, 0x5a5a0000 + pid))
    for pid in range(IO_FIRST - 1, IO_LAST + 2):
        m.write(OUT, b'\xee' * 8)
        r0 = m.call(GET_VALUE, pid, OUT)
        if IO_FIRST <= pid <= IO_LAST:
            assert (r0, m.read(OUT, 8)) == (0, struct.pack('<B3sI', pid - IO_FIRST + 1, b'\xee' * 3, 0x5a5a0000 + pid)), hex(pid)
        else:
            assert (r0, m.read(OUT, 8)) == ((-3) & 0xffffffff, b'\xee' * 8), hex(pid)


CALLER = {STEP_SET: STEP + 0xde, SET: 0x28d93dac, RESET: 0x28dceea6}  # a bl to each: the step's, 0x28d93d8c's (masterVolume), a click's


@pytest.mark.firmware
@pytest.mark.parametrize('setter', setting_ids.SETTERS, ids=('step', 'set', 'reset'))
def test_each_stock_setter_sends_the_trim_as_it_stores_it(m4emu, setter):
    """A turn of USB In 1/2 Trim goes through the step (the turn's b.w at 0x28dcefc0) to STEP_SET, and a click to RESET, which takes
    the record's default ({type +0x18, value +0x28}); other code, 0x28d93d8c for one, sets I/O settings with SET. Each sends the
    {type, value} to the app parameter with PARAM_SEND, under the handle in the record (+0x1c), then stores that type and value in
    the record: so GET_VALUE hands um_mode the number the stock last sent, and the DSP gets the trim as it would without the
    feature."""
    read = reader(stock_e0())
    assert branch_target(0x28dcefc0, read(0x28dcefc0, 4)) == STEP
    assert branch_target(CALLER[setter], read(CALLER[setter], 4)) == setter
    m = stock_code(m4emu)
    m.stub(MEMSET, lambda m: m.write(m.reg('r0'), bytes([m.reg('r1') & 0xff]) * m.reg('r2')))
    m.stub(APP_INSTANCE, lambda m: m.reg('r0', INST))
    m.stub(CHANGE_MESSAGE, lambda m: m.reg('r0', 0))
    sent = []

    def param_send(m):
        sent.append((m.reg('r0'), m.reg('r1'), m.reg('r2'), m.read(m.reg('r3'), 8)))
        m.reg('r0', 0)
    m.stub(PARAM_SEND, param_send)
    m.u32(io_record(TRIM_ID) + 0x1c, HANDLE)
    m.u32(SCTX + 0xc, PCTX - 4)
    m.write(io_record(TRIM_ID) + 4, struct.pack('<B3xf', TRIM_TYPE + 1, -6.0))
    m.u8(io_record(TRIM_ID) + 0x18, TRIM_TYPE)
    m.write(io_record(TRIM_ID) + 0x28, struct.pack('<f', 0.0))
    if setter == RESET:
        trim = 0.0
        assert m.call(RESET, SCTX, TRIM_ID, 1) == 0
    else:
        trim = -19.4
        m.write(OUT, struct.pack('<B3xf', TRIM_TYPE, trim))
        assert m.call(setter, SCTX, TRIM_ID, OUT, 1) == 0
    value = struct.pack('<B3xf', TRIM_TYPE, trim)
    assert [(ctx, inst, handle, v[0], v[4:]) for ctx, inst, handle, v in sent] == [(PCTX, INST, HANDLE, TRIM_TYPE, value[4:])]
    assert m.read(io_record(TRIM_ID) + 4, 8) == value
    m.write(DST, b'\xee' * 8)
    assert m.call(GET_VALUE, TRIM_ID, DST) == 0 and m.read(DST, 8) == struct.pack('<B3sf', TRIM_TYPE, b'\xee' * 3, trim)


# ---- the Output Mixer's setting (tools/features/io_mixer.py), which rides in the mode code: + 16 while it is On

MIX_ID = IDS['io_mixer.on']
LEVEL_IDS = [IDS[f'output_mixer.{d}_{x}'] for d in usbmon.MIX_DESTS for x in usbmon.MIX_SOURCES]
LEVEL_DEFAULTS = [om.SETTINGS[i].default for i in range(24)]
CC_ID = IDS['output_mixer.cc']
INPUT_KEYS = [f'{side}_{src}' for side in usbmon.IN_SIDES for src in usbmon.IN_SOURCES] + ['on']   # as um_levels sends them
INPUT_IDS = [IDS[f'input_mixer.{k}'] for k in INPUT_KEYS]
INPUT_XPS = [usbmon.IN_FIRST + i for i in range(8)] + [usbmon.INPUT_ON]
INPUT_DEFAULTS = [{s.key: s for s in im.SETTINGS}[k].default for k in INPUT_KEYS]
OUT_IDS = [IDS[f'output_mixer.{d}_level'] for d in usbmon.MIX_DESTS]     # each output's own level, sent last
N_CODES = 24 + 9 + 6
VSET, CONTROLLERS_CC = 0x28e90000, 0x28dde408
IS_CURRENT, REDRAW = 0x28d96134, 0x28db8508


class MixMonitor(Monitor):
    """usb_monitor.s built with IO_MIX 1; GET_VALUE answers self.mix for the Output Mixer setting."""

    def __init__(self, m4emu):
        if 'mix' not in _code:
            _code['mix'] = m4emu.assemble('src/m4/usb_monitor.s', MODS, IDS, virt_set=VSET,
                                          inc={'io_mix.inc': um.io_mix_inc(True, None)})
        saved, _code['um'] = _code.get('um'), _code['mix']
        try:
            super().__init__(m4emu)
        finally:
            if saved is None:
                del _code['um']
            else:
                _code['um'] = saved
        self.stored, self.cc = [], None
        self.m.stub(VSET, self.vset)
        self.m.stub(CONTROLLERS_CC)
        self.showing, self.redraws = 0, 0
        self.m.stub(IS_CURRENT, lambda m: m.reg('r0', self.showing if m.reg('r0') == 3 else 0))
        self.m.stub(REDRAW, self.redraw)

    def redraw(self, m):
        assert (m.reg('r0'), m.reg('r1')) == (0, 1)
        self.redraws += 1

    def vset(self, m):
        pid, value = m.reg('r0'), m.reg('r1')
        self.stored.append((pid, value))
        if pid in LEVEL_IDS:
            self.levels = {**self.levels, LEVEL_IDS.index(pid): value}
        if pid in OUT_IDS:
            self.outs = {**self.outs, OUT_IDS.index(pid): value}
        m.reg('r0', 0)

    def midi(self, cc, value):
        """MIDI receive's call of CONTROLLERS_CC(table, 8, cc, value / 127.0) through um_midi -> its SET_OUTPUT calls."""
        f = struct.unpack('<I', struct.pack('<f', value / 127.0))[0]
        before = len(self.m.calls(SET_OUTPUT))
        self.m.call(MOD + self.sym['um_midi'], 0x28125d30, 8, cc, f)
        return [tuple(c[:3]) for c in self.m.calls(SET_OUTPUT)[before:]]

    mix = None
    levels = {}                         # crosspoint -> what GET_VALUE answers for that level (absent: unset)
    inputs = {}                         # INPUT_IDS index -> what GET_VALUE answers for that Input Mixer setting
    outs = {}                           # row -> what GET_VALUE answers for that output's own level

    def get_value(self, m):
        pid = m.reg('r0')
        if pid == CC_ID:
            if self.cc is None:
                m.reg('r0', -1)
            else:
                m.write(m.reg('r1'), struct.pack('<II', 2, self.cc))
                m.reg('r0', 0)
            return
        if pid in OUT_IDS:
            i = OUT_IDS.index(pid)
            if i not in self.outs:
                m.reg('r0', -1)
            else:
                m.write(m.reg('r1'), struct.pack('<II', 2, self.outs[i]))
                m.reg('r0', 0)
            return
        if pid in INPUT_IDS:
            i = INPUT_IDS.index(pid)
            if i not in self.inputs:
                m.reg('r0', -1)
            else:
                m.write(m.reg('r1'), struct.pack('<II', 2, self.inputs[i]))
                m.reg('r0', 0)
            return
        if pid in LEVEL_IDS:
            xp = LEVEL_IDS.index(pid)
            if xp not in self.levels:
                m.reg('r0', -1)
            else:
                m.write(m.reg('r1'), struct.pack('<II', 2, self.levels[xp]))
                m.reg('r0', 0)
            return
        if pid != MIX_ID:
            return super().get_value(m)
        if self.mix is None:
            m.reg('r0', -1)
        else:
            m.write(m.reg('r1'), struct.pack('<II', 2, self.mix))
            m.reg('r0', 0)


    def param(self, m):
        kind, value = struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))
        if value < usbmon.LEVEL_BASE:
            return super().param(m)
        assert (m.reg('r0'), m.reg('r1'), m.reg('r2')) == (PCTX, INST, HANDLE)
        code = int(value) - usbmon.LEVEL_BASE
        assert value == int(value), 'a level code is a whole float'
        self.sent.append((kind, code >> 7, code & 127))
        self.events.append('level')

    @property
    def sent(self):
        return self.__dict__.setdefault('_sent', [])


@pytest.fixture
def mix(m4emu):
    return MixMonitor(m4emu)


@pytest.mark.parametrize('on, value', [(None, 0), (0, MAIN_SEND), (1, 0), (1, SEND_USB), (1, MAIN_SEND)])
def test_the_mixer_rides_in_the_mode_code(mix, on, value):
    mix.mix, mix.value = on, value
    mix.send(CTX, APP, 0, MAIN)
    assert mix.modes == [(TRIM_TYPE, value + 16 * bool(on), -12.5)]


def test_a_mixer_turn_sends_path_a_again(mix):
    mix.mix, mix.value = 0, 0
    mix.send(CTX, APP, 0, MAIN)
    assert mix.apply('um_changed', 0x3333, MIX_ID) == []          # nothing changed yet
    mix.mix = 1
    assert mix.apply('um_changed', 0x3333, MIX_ID) == [(0x2844adcc, 9, MAIN)]
    mix.send(CTX, APP, 0, MAIN)
    assert mix.modes[-1][1] == 16
    assert mix.apply('um_page', 0x3333) == []


def test_without_the_mixer_its_setting_is_ignored(mon):
    mon.send(CTX, APP, 0, MAIN)
    assert mon.apply('um_changed', 0x3333, MIX_ID) == []
    assert mon.modes == [(TRIM_TYPE, 0, -12.5)]


def test_the_mixer_needs_usb_monitoring():
    from features import io_mixer

    class P:
        values = {'io_mixer': {}}
    with pytest.raises(SystemExit):
        io_mixer.apply(P())
    P.values = {'io_mixer': {}, 'usb_monitor': {}}
    io_mixer.apply(P())


def test_the_levels_are_24_consecutive_ids_in_the_mixers_row_order_with_stock_routing_as_their_defaults():
    assert LEVEL_IDS == list(range(LEVEL_IDS[0], LEVEL_IDS[0] + 24)) and LEVEL_IDS[-1] <= 0xff     # um_changed's range check
    assert [s.key for s in om.SETTINGS[:24]] == [f'{d}_{x}' for d in usbmon.MIX_DESTS for x in usbmon.MIX_SOURCES]
    assert (om.STEP_0DB, om.STEPS) == (usbmon.STEP_0DB, usbmon.STEPS)
    for d in usbmon.MIX_DESTS:
        for i, x in enumerate(usbmon.MIX_SOURCES):
            s = om.SETTINGS[usbmon.MIX_DESTS.index(d) * 4 + i]
            assert s.default == (om.STEP_0DB if usbmon.MIX_STOCK[d][i] else 0), s.key
    assert om.VALUES[0] == b'Off' and om.VALUES[1] == b'-60 dB' and om.VALUES[61] == b'0 dB' and om.VALUES[-1] == b'+12 dB'


def test_each_send_of_path_a_sends_every_level_after_the_mode(mix):
    mix.mix = 1
    mix.send(CTX, APP, 0, MAIN)
    assert mix.events == ['destination', 'mode'] + ['level'] * N_CODES
    assert mix.sent[:24] == [(3, xp, LEVEL_DEFAULTS[xp]) for xp in range(24)], 'unset: the defaults, stock routing'
    assert mix.sent[24:33] == [(3, xp, d) for xp, d in zip(INPUT_XPS, INPUT_DEFAULTS)], 'then the Input Mixer, On (Off) last'
    assert mix.sent[33:] == [(3, usbmon.OUT_FIRST + r, 61) for r in range(6)], 'then each output at 0 dB'
    mix.levels = {0: 0, 9: 55, 23: 73, 5: 74, 6: 0xffffffff}          # 74 and up: above max, the default
    mix.sent.clear()
    mix.send(CTX, APP, 0, MAIN)
    want = {**dict(enumerate(LEVEL_DEFAULTS)), 0: 0, 9: 55, 23: 73}
    assert mix.sent[:24] == [(3, xp, want[xp]) for xp in range(24)]


def test_a_level_code_is_patch_usbmons(mix):
    mix.levels = {xp: (7 * xp) % 74 for xp in range(24)}
    seen = []
    mix.m.stub(PARAM_SEND, lambda m: seen.append(struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))[1]))
    mix.send(CTX, APP, 0, MAIN)
    want = [usbmon.level_code(d, x, None if not (7 * xp) % 74 else (7 * xp) % 74 - usbmon.STEP_0DB)
            for xp, (d, x) in enumerate((d, x) for d in usbmon.MIX_DESTS for x in usbmon.MIX_SOURCES)]
    assert seen[1:25] == want


def test_a_level_turn_sends_path_a_again(mix):
    mix.mix = 1
    mix.send(CTX, APP, 0, MAIN)
    for pid in (LEVEL_IDS[0], LEVEL_IDS[13], LEVEL_IDS[23]):
        assert mix.apply('um_changed', 0x3333, pid) == [(0x2844adcc, 9, MAIN)], hex(pid)
        mix.send(CTX, APP, 0, MAIN)                     # what SET_OUTPUT does: the send again, which sets the mode code back
        assert mix.apply('um_page', 0x3333) == []
    assert mix.apply('um_changed', 0x3333, LEVEL_IDS[0] - 1) == [] and mix.apply('um_changed', 0x3333, LEVEL_IDS[23] + 1) == []


def test_without_the_mixer_a_level_turn_is_ignored(mon):
    mon.send(CTX, APP, 0, MAIN)
    assert mon.apply('um_changed', 0x3333, LEVEL_IDS[0]) == [] and mon.events == ['destination', 'mode']


def test_midi_ccs_are_off_by_default_and_go_on_to_the_controllers(mix):
    mix.send(CTX, APP, 0, MAIN)
    for cc in (82, 93, 105, 104, 127, 20):
        assert mix.midi(cc, 100) == []
        assert tuple(mix.m.calls(CONTROLLERS_CC)[-1])[:3] == (0x28125d30, 8, cc), 'the stock call, as it came'
    assert mix.stored == []


@pytest.mark.parametrize('setting, first', [(1, 82), (2, 90)])
def test_a_cc_in_the_mixers_window_sets_its_level_and_sends_that_code_alone(mix, setting, first):
    assert om.CC_FIRST[setting] == first
    mix.mix, mix.cc = 1, setting
    mix.send(CTX, APP, 0, MAIN)
    stock = len(mix.m.calls(CONTROLLERS_CC))
    for xp, value, step in ((0, 127, 73), (23, 0, 0), (9, 106, 61), (5, 1, 1), (12, 64, 37)):
        sent = len(mix.sent)
        assert mix.midi(first + xp, value) == [], 'no destination change'
        assert mix.stored[-1] == (LEVEL_IDS[xp], step), (xp, value)
        assert mix.sent[sent:] == [(3, xp, step)], 'its one code'
    assert len(mix.m.calls(CONTROLLERS_CC)) == stock, "a level CC is the mixer's alone"
    for cc in (first - 1, first + om.N_CCS):
        assert mix.midi(cc, 127) == [] and tuple(mix.m.calls(CONTROLLERS_CC)[-1])[2] == cc


@pytest.mark.parametrize('mixer', [True, False])
def test_the_midi_hook_is_built_with_the_mixer_alone(mixer):
    owned = []

    class Hook:
        stock = 0x28df5761

        def to(self, x):
            pass

    class P:
        values = {'usb_monitor': {}, **({'io_mixer': {}} if mixer else {})}

        def own_entry(self, *a):
            return Hook()

        def module(self, *a, **k):
            return {n: 0x28e60000 for n in ('um_send', 'um_changed', 'um_page', 'um_midi')}

        def chain_entry(self, *a, **k):
            pass

        def next(self):
            return 0x28e61000

        def add(self, b):
            return 0x28e61000

        def own_call(self, site, stock, what, handler):
            owned.append((site, stock))
    um.apply(P())
    assert owned == ([(0x28d9b91a, 0x28dde408)] if mixer else [])


def test_the_input_mixers_settings_go_down_with_the_levels(mix):
    assert INPUT_IDS == list(range(INPUT_IDS[-1], INPUT_IDS[-1] + 9))[1:] + [INPUT_IDS[-1]], 'On, then 8 levels, consecutive'
    assert [s.default for s in im.SETTINGS] == [0, 61, 0, 0, 0, 0, 61, 0, 0], 'Off; L from Main L, R from Main R'
    mix.mix = 1
    mix.inputs = {0: 50, 3: 0, 7: 73, 8: 1, 5: 99}      # 99: above max, the default
    mix.send(CTX, APP, 0, MAIN)
    want = dict(enumerate(INPUT_DEFAULTS)) | {0: 50, 3: 0, 7: 73, 8: 1}
    assert mix.sent[24:33] == [(3, INPUT_XPS[i], want[i]) for i in range(9)]
    seen = []
    mix.m.stub(PARAM_SEND, lambda m: seen.append(struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))[1]))
    mix.send(CTX, APP, 0, MAIN)
    side = lambda i: usbmon.IN_SIDES[i // 4]
    src = lambda i: usbmon.IN_SOURCES[i % 4]
    assert seen[25:33] == [usbmon.input_code(side(i), src(i), None if not want[i] else want[i] - 61) for i in range(8)]
    assert seen[33] == usbmon.input_on_code(True)


def test_an_input_mixer_turn_sends_path_a_again(mix):
    mix.mix = 1
    mix.send(CTX, APP, 0, MAIN)
    for pid in INPUT_IDS:
        assert mix.apply('um_changed', 0x3333, pid) == [(0x2844adcc, 9, MAIN)], hex(pid)
        mix.send(CTX, APP, 0, MAIN)
    assert mix.apply('um_changed', 0x3333, max(OUT_IDS) + 1) == []


def test_each_outputs_own_level_goes_down_last_and_by_midi_after_the_levels(mix):
    mix.mix, mix.cc = 1, 1
    mix.outs = {0: 50, 5: 0}
    mix.send(CTX, APP, 0, MAIN)
    seen = []
    mix.m.stub(PARAM_SEND, lambda m: seen.append(struct.unpack('<Bxxxf', m.read(m.reg('r3'), 8))[1]))
    mix.send(CTX, APP, 0, MAIN)
    want = {0: -11, 5: None}
    assert seen[34:] == [usbmon.output_code(d, want.get(r, 0)) for r, d in enumerate(usbmon.MIX_DESTS)]
    for r, pid in enumerate(OUT_IDS):
        assert mix.apply('um_changed', 0x3333, pid) == [(0x2844adcc, 9, MAIN)], hex(pid)
        mix.send(CTX, APP, 0, MAIN)
        assert mix.midi(82 + 24 + r, 127) == []
        assert mix.stored[-1] == (pid, 73)


def test_the_input_mixers_levels_come_after_on_midi_and_a_cc_repaints_global_settings(mix):
    mix.mix, mix.cc = 1, 2
    mix.send(CTX, APP, 0, MAIN)
    for i, key in enumerate(INPUT_KEYS[:8]):
        sent = len(mix.sent)
        assert mix.midi(90 + 30 + i, 127) == [], key
        assert mix.stored[-1] == (IDS[f'input_mixer.{key}'], 73)
        assert mix.sent[sent:] == [(3, usbmon.IN_FIRST + i, 73)]
    assert mix.redraws == 0, 'Global Settings not showing'
    mix.showing = 1
    mix.midi(90, 64)
    assert mix.redraws == 1


def test_a_cc_before_any_send_of_path_a_only_stores(mix):
    mix.mix, mix.cc = 1, 1
    assert mix.midi(82, 0) == [] and mix.sent == []
    assert mix.stored == [(LEVEL_IDS[0], 0)]


def test_a_long_fast_sweep_sends_one_code_a_cc_and_nothing_else(mix):
    """A pedal or LFO sweep: every CC its level and its one code; no destination, no other level, the stock call untouched."""
    mix.mix, mix.cc = 1, 1
    mix.send(CTX, APP, 0, MAIN)
    sent, stock = len(mix.sent), len(mix.m.calls(CONTROLLERS_CC))
    values = [v for _ in range(4) for v in list(range(128)) + list(range(127, -1, -1))]
    for v in values:
        assert mix.midi(82 + 24, v) == []
    assert mix.sent[sent:] == [(3, usbmon.OUT_FIRST, round(v * 73 / 127)) for v in values]
    assert len(mix.m.calls(CONTROLLERS_CC)) == stock and mix.redraws == 0


# ---- MIDI Learn (src/m4/usb_monitor.s ml_cc): a setting held down binds the next controller; the bindings in HXtra's store

HS_GET, HS_PUT, HS_DATA = 0x28d90300, 0x28d90400, 0x28700000
VIRT_HELD, VIRT_POS, CHANGED_ALL = 0x28700010, 0x28d90600, 0x28dceb30    # the engine's held setting and virt_pos; CHANGED
STORE = {'hs_get': HS_GET & ~1, 'hs_put': HS_PUT & ~1, 'hs_data': HS_DATA}
VIRT = {'virt_held': VIRT_HELD, 'virt_pos': VIRT_POS}
B = 0xcb                                    # ML_BASE: a table byte is the learned setting's ID - B


class LearnMonitor(MixMonitor):
    """MixMonitor built with LEARN 1 against a fake store: self.record is tag 2's bytes (None: none), self.puts each put."""

    def __init__(self, m4emu):
        if 'learn' not in _code:
            _code['learn'] = m4emu.assemble('src/m4/usb_monitor.s', MODS, IDS, virt_set=VSET,
                                            inc={'io_mix.inc': um.io_mix_inc(True, STORE, VIRT)})
        saved, _code['mix'] = _code.get('mix'), _code['learn']
        try:
            super().__init__(m4emu)
        finally:
            if saved is None:
                del _code['mix']
            else:
                _code['mix'] = saved
        self.record, self.puts, self.gets = None, [], 0
        self.m.u32(HS_DATA, 1)              # loaded
        self.m.stub(HS_GET, self.hs_get)
        self.m.stub(HS_PUT, self.hs_put)
        self.m.write(VIRT_HELD, bytes(4))
        self.positions, self.pos_changes = [], 1    # each virt_pos (ID, position), and what it answers
        self.m.stub(VIRT_POS, self.virt_pos)
        self.m.stub(CHANGED_ALL)

    def virt_pos(self, m):
        self.positions.append((m.reg('r0'), struct.unpack('<f', struct.pack('<I', m.reg('r1')))[0]))
        m.reg('r0', self.pos_changes)

    def hs_get(self, m):
        assert (m.reg('r0'), m.reg('r2')) == (2, 130)
        self.gets += 1
        if self.record is None:
            m.reg('r0', (1 << 32) - 1)
        else:
            m.write(m.reg('r1'), self.record[:130])
            m.reg('r0', len(self.record))

    def hs_put(self, m):
        assert m.reg('r0') == 2
        self.record = m.read(m.reg('r1'), m.reg('r2'))
        self.puts.append(self.record)
        m.reg('r0', 0)

    def hold(self, pid):
        self.m.write(VIRT_HELD, struct.pack('<H', pid))

    def exp(self, pedal, position):
        """The EXP listener's tail call CONTROLLERS_CC(table, pedal, -, position) through um_exp -> its SET_OUTPUT calls."""
        f = struct.unpack('<I', struct.pack('<f', position))[0]
        before = len(self.m.calls(SET_OUTPUT))
        self.m.call(MOD + self.sym['um_exp'], 0x28125d30, pedal, 0x55, f)
        return [tuple(c[:3]) for c in self.m.calls(SET_OUTPUT)[before:]]

    def held(self):
        return struct.unpack('<H', self.m.read(VIRT_HELD, 2))[0]


@pytest.fixture
def learn(m4emu):
    return LearnMonitor(m4emu)


def test_without_a_binding_or_a_hold_a_cc_goes_on_as_before(learn):
    learn.send(CTX, APP, 0, MAIN)
    assert learn.midi(23, 100) == [] and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[:3] == (0x28125d30, 8, 23)
    assert learn.stored == [] and learn.puts == [] and learn.gets == 1, 'the table read once from the store'
    learn.midi(21, 1)
    assert learn.gets == 1


def test_a_held_level_takes_the_next_cc_and_keeps_it(learn):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(LEVEL_IDS[9])
    stock = len(learn.m.calls(CONTROLLERS_CC))
    sent = len(learn.sent)
    assert learn.midi(23, 127) == []
    assert learn.stored[-1] == (LEVEL_IDS[9], 73) and learn.sent[sent:] == [(3, 9, 73)], 'bound and applied at once'
    assert learn.held() == 0, 'one binding a press'
    assert learn.puts == [bytes(23) + bytes([LEVEL_IDS[9] - B]) + bytes(106)]
    learn.midi(23, 0)
    assert learn.stored[-1] == (LEVEL_IDS[9], 0) and len(learn.m.calls(CONTROLLERS_CC)) == stock
    learn.midi(21, 64)
    assert tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == 21, 'another CC still goes on'


def test_a_level_keeps_one_learned_cc_and_a_learned_cc_wins_over_the_window(learn):
    learn.mix, learn.cc = 1, 1              # the window: CC 82..119
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(LEVEL_IDS[0])
    learn.midi(23, 10)
    learn.hold(LEVEL_IDS[0])
    learn.midi(22, 10)
    assert learn.record[23] == 0 and learn.record[22] == LEVEL_IDS[0] - B, 'the level moved to its new CC'
    learn.hold(OUT_IDS[2])
    learn.midi(83, 127)                     # the window's level 1, now learned to Send L's own level
    assert learn.stored[-1] == (OUT_IDS[2], 73) and learn.record[83] == OUT_IDS[2] - B
    learn.hold(INPUT_IDS[7])
    learn.midi(30, 127)
    assert learn.stored[-1] == (INPUT_IDS[7], 73) and learn.record[30] == INPUT_IDS[7] - B
    assert learn.positions == [], 'the levels take their own path, not virt_pos'


def test_forget_lets_a_levels_cc_go(learn):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(LEVEL_IDS[3])
    learn.midi(25, 127)
    learn.m.call(MOD + learn.sym['ml_forget'], LEVEL_IDS[1])     # another level: nothing to let go
    assert learn.record[25] == LEVEL_IDS[3] - B
    learn.m.call(MOD + learn.sym['ml_forget'], LEVEL_IDS[3])
    assert learn.record == bytes(130)
    learn.midi(25, 0)
    assert learn.stored[-1] == (LEVEL_IDS[3], 73) and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == 25


def test_the_bindings_come_from_the_store_and_wait_for_its_load(learn):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.record = bytes(24) + bytes([LEVEL_IDS[4] - B]) + bytes(103)
    learn.m.u32(HS_DATA, 0)                 # not loaded yet: nothing learned, nothing read
    learn.midi(24, 127)
    assert learn.gets == 0 and learn.stored == []
    learn.m.u32(HS_DATA, 1)
    learn.midi(24, 127)
    assert learn.gets == 1 and learn.stored[-1] == (LEVEL_IDS[4], 73)


def test_the_learn_build_takes_the_store_and_the_engine():
    inc = um.io_mix_inc(True, {'hs_get': 0x28e61000, 'hs_put': 0x28e61100, 'hs_data': 0x28e61200}, VIRT)
    assert '.equ LEARN, 1\n' in inc and '.equ HS_GET, 0x28e61001\n' in inc and '.equ HS_DATA, 0x28e61200\n' in inc
    assert f'.equ VIRT_HELD, {VIRT_HELD:#x}\n' in inc and f'.equ VIRT_POS, {VIRT_POS | 1:#x}\n' in inc
    assert '.equ LEARN, 0\n' in um.io_mix_inc(True, None) and '.equ LEARN, 0\n' in um.io_mix_inc(False, None)
    assert '.equ LEARN, 0\n' in um.io_mix_inc(True, STORE, None), 'no engine, no Learn'


@pytest.mark.parametrize('store', [None, STORE])
def test_the_words_stm_and_ldm_take_are_aligned(m4emu, store):
    """um_ctx takes stmia/ldmia, which fault on the M4 at an unaligned address (unicorn does not): HXtra_learn_1 put it at +0x50a,
    and the faulting boot left the unit without HXtra's USB commands."""
    for mixer in (True, False):
        _, sym = m4emu.assemble('src/m4/usb_monitor.s', MODS, IDS, virt_set=VSET, inc={'io_mix.inc': um.io_mix_inc(mixer, store if mixer else None, VIRT)})
        for name in ('um_sent', 'um_ctx', 'ml_view', 'ml_table'):
            if name in sym:
                assert sym[name] % 4 == 0, (mixer, name, hex(sym[name]))


def test_a_held_level_takes_an_exp_pedal_and_the_stock_still_gets_every_move(learn):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    assert learn.exp(1, 0.5) == [] and learn.stored == [] and learn.puts == []
    assert tuple(learn.m.calls(CONTROLLERS_CC)[-1])[:2] == (0x28125d30, 1)
    learn.hold(OUT_IDS[0])
    sent = len(learn.sent)
    learn.exp(2, 1.0)
    assert learn.stored[-1] == (OUT_IDS[0], 73) and learn.sent[sent:] == [(3, 34, 73)]
    assert learn.record[129] == OUT_IDS[0] - B and learn.record[128] == 0 and learn.held() == 0
    calls = learn.m.calls(CONTROLLERS_CC)
    learn.exp(2, 0.0)
    assert learn.stored[-1] == (OUT_IDS[0], 0)
    assert len(learn.m.calls(CONTROLLERS_CC)) == len(calls) + 1 and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[:2] == (0x28125d30, 2)
    learn.exp(1, 1.0)
    assert learn.stored[-1] == (OUT_IDS[0], 0), 'EXP 1 is not learned'


def test_a_128_byte_table_still_reads(learn):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.record = bytes(24) + bytes([LEVEL_IDS[4] - B]) + bytes(103)
    learn.exp(1, 1.0)
    learn.midi(24, 127)
    assert learn.stored == [(LEVEL_IDS[4], 73)], 'the CC as before; EXP 1 unlearned'


def test_any_virtual_setting_takes_a_controller_through_virt_pos_and_changed(learn):
    path_a = IDS['usb_monitor.path_a']
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(path_a)
    stock = len(learn.m.calls(CONTROLLERS_CC))
    learn.midi(23, 127)
    assert learn.record[23] == path_a - B and learn.positions == [(path_a, 1.0)] and learn.stored == []
    assert [tuple(c[:2]) for c in learn.m.calls(CHANGED_ALL)] == [(MOD + learn.sym['ml_view'], path_a)]
    assert learn.m.read(MOD + learn.sym['ml_view'] + 0xa, 1) == b'\xff', 'no section: the stock repaint does nothing'
    assert len(learn.m.calls(CONTROLLERS_CC)) == stock, 'a learned CC is the setting\'s alone'
    learn.showing = 1
    learn.apply('um_page', 0x3333)          # Global Settings painted: its panel kept
    learn.pos_changes = 0                   # the setting held that value already: nothing to hear, nothing to repaint
    redraws = len(learn.m.calls(REDRAW))
    learn.midi(23, 127)
    assert len(learn.m.calls(CHANGED_ALL)) == 1 and len(learn.m.calls(REDRAW)) == redraws
    learn.pos_changes = 1
    learn.exp(1, 0.25)
    assert learn.positions[-1] == (path_a, 1.0), 'EXP 1 is not learned'
    learn.hold(path_a)
    learn.exp(1, 0.25)
    assert learn.record[128] == path_a - B and learn.record[23] == 0, 'one controller a setting'
    assert learn.positions[-1] == (path_a, 0.25) and len(learn.m.calls(REDRAW)) == redraws + 1, 'Global Settings repainted'
    assert tuple(learn.m.calls(CHANGED_ALL)[-1])[:2] == (0x3333, path_a), 'showing: the real panel, so its slot repaints'


def test_held_ids_outside_the_virtual_range_bind_nothing(learn):
    learn.send(CTX, APP, 0, MAIN)
    for pid in (0x40, B):
        learn.hold(pid)
        learn.midi(23, 127)
        assert learn.puts == [] and learn.held() == 0 and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == 23


def test_forget_of_any_setting(learn):
    path_a = IDS['usb_monitor.path_a']
    learn.hold(path_a)
    learn.midi(23, 127)
    learn.hold(path_a)
    learn.exp(2, 1.0)
    learn.hold(path_a)
    learn.midi(21, 127)
    assert learn.record[21] == path_a - B and learn.record[23] == learn.record[129] == 0
    learn.m.call(MOD + learn.sym['ml_forget'], path_a)
    assert learn.record == bytes(130)


DLG_KIND, DLG_REQUEST, DLG_CLOSE, DLG_DONE, STR_SET = 0x28128244, 0x28d9675e, 0x28d967b0, 0x28d9625c, 0x28daad94
STACK_TOP = 0x28f00000                      # m4emu's: the SP a function M4.call runs starts with


def dialog(learn, kind):
    learn.m.write(DLG_KIND, bytes([kind]))
    learn.m.stub(DLG_REQUEST, code=struct.pack('<H', 0xbd10))       # the opener's tail: pop {r4, pc}
    for fn in (DLG_CLOSE, DLG_DONE, STR_SET):
        learn.m.stub(fn)


def test_forget_alls_press_opens_the_dialog_as_hxtras_kind_and_ends_the_learn_hold(learn):
    dialog(learn, 3)
    clear = IDS['mixer_page.learn_clear']
    learn.hold(clear)                       # virt_click armed it before CHANGED
    assert learn.apply('um_changed', 0x3333, clear) == []
    assert learn.m.read(DLG_KIND, 1)[0] == 5 and len(learn.m.calls(DLG_REQUEST)) == 1, 'the opener past its own kind 3'
    assert learn.held() == 0, 'the dialog takes the release: no binding to Forget All'
    learn.m.write(DLG_KIND, bytes([0]))
    learn.apply('um_changed', 0x3333, IDS['usb_monitor.path_a'])
    assert learn.m.read(DLG_KIND, 1)[0] == 0 and len(learn.m.calls(DLG_REQUEST)) == 1, 'any other setting: no dialog'


def test_the_dialog_paints_hxtras_text_and_closes_on_a_kind_nobody_knows(learn):
    dialog(learn, 5)
    learn.m.u32(DLG_KIND - 4, 300)
    learn.m.call(MOD + learn.sym['ml_dlg_paint'])
    assert learn.m.u32(DLG_KIND - 4) == 0, 'no countdown, as "Clear custom name?"'
    (r0, r1, _, _), = learn.m.calls(STR_SET)
    assert r0 == STACK_TOP + 8, "the paint's string at sp + 8"
    assert learn.m.read(r1, 19) == b'Forget MIDI Learn?\0' and learn.m.calls(DLG_CLOSE) == []
    learn.m.write(DLG_KIND, bytes([9]))
    learn.m.call(MOD + learn.sym['ml_dlg_paint'])
    assert len(learn.m.calls(DLG_CLOSE)) == 1 and len(learn.m.calls(STR_SET)) == 1


def test_the_dialogs_ok_forgets_every_binding_for_hxtras_kind_alone(learn):
    path_a = IDS['usb_monitor.path_a']
    for pid, cc in ((path_a, 23), (LEVEL_IDS[0], 21), (LEVEL_IDS[1], None)):
        learn.hold(pid)
        learn.midi(cc, 127) if cc else learn.exp(1, 1.0)
    assert learn.record.count(0) == 127
    dialog(learn, 4)                        # Swap Up/Down: its own action, then DLG_DONE
    learn.m.call(MOD + learn.sym['ml_dlg_ok'])
    assert len(learn.m.calls(DLG_DONE)) == 1 and learn.record.count(0) == 127
    learn.m.write(DLG_KIND, bytes([5]))
    learn.m.call(MOD + learn.sym['ml_dlg_ok'])
    assert learn.record == bytes(130) and len(learn.m.calls(DLG_DONE)) == 1, 'cleared and stored; no DLG_DONE'
    seen = len(learn.positions)
    learn.midi(23, 127)
    assert len(learn.positions) == seen and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[:3] == (0x28125d30, 8, 23), "CC 23: the stock's"


def test_learn_builds_own_the_dialogs_paint_and_ok():
    owned, put = [], []

    class Hook:
        stock = 0x28df5761

        def to(self, x):
            pass

    class Mod(dict):
        symbols = {'virt_forget': 0x28e70000, 'virt_held': 0x28e70004, 'virt_pos': 0x28e70100}

    class P:
        values = {'usb_monitor': {}, 'io_mixer': {}}
        modules = {um.hs.MODULE: {'hs_get': 1, 'hs_put': 2, 'hs_data': 3}, um.VIRT: Mod(Mod.symbols)}

        def own_entry(self, *a):
            return Hook()

        def module(self, *a, **k):
            return {n: 0x28e60000 for n in ('um_send', 'um_changed', 'um_page', 'um_midi', 'um_exp', 'ml_forget', 'ml_dlg_paint', 'pm_cc',
                                            'ml_dlg_ok')}

        def chain_entry(self, *a, **k):
            pass

        def add(self, b):
            return 0x28e61000

        def next(self):
            return 0x28e61000

        def cave_put(self, *a):
            put.append(a)

        def own_call(self, site, stock, what, handler):
            owned.append((site, stock))
    um.apply(P())
    assert owned == [(0x28d9b91a, 0x28dde408), (0x28d947fe, 0x28dde408), (0x28dcc6ee, 0x28d967b0), (0x28dcc4f2, 0x28d9625c)]


@pytest.mark.parametrize('cc', [9, 11, 15, 20, 37, 40, 42])
def test_a_held_setting_never_takes_a_fixed_map_cc(learn, cc):
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.hold(LEVEL_IDS[9])
    learn.midi(cc, 100)
    assert learn.held() == LEVEL_IDS[9] and learn.puts == [], 'still held, nothing bound'
    assert tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == cc, 'went on to the stock'
    learn.midi(21, 100)
    assert learn.puts[-1][21] == LEVEL_IDS[9] - B, 'the next allowed CC binds'


def test_a_learned_byte_on_a_fixed_map_cc_is_ignored(learn):
    learn.record = bytes(9) + bytes([LEVEL_IDS[0] - B]) + bytes(120)     # a store written by an older build
    learn.mix = 1
    learn.send(CTX, APP, 0, MAIN)
    learn.midi(9, 127)
    assert learn.stored == [] and tuple(learn.m.calls(CONTROLLERS_CC)[-1])[2] == 9


def test_learn_refuses_exactly_the_fixed_map_ccs_across_0_to_127(learn):
    """The mask ml_fixed against the spec's list (panel-midi.md): CC 9, 11..20 and 37..42; every other CC a held setting takes, with the first CC bound and the held setting let go."""
    fixed = {9, *range(11, 21), *range(37, 43)}
    refused, bound = set(), set()
    for cc in range(128):
        learn.puts.clear()
        learn.mix = 1
        learn.send(CTX, APP, 0, MAIN)
        learn.hold(LEVEL_IDS[9])
        learn.midi(cc, 100)
        if learn.held() == LEVEL_IDS[9] and not learn.puts:
            refused.add(cc)
        else:
            bound.add(cc)
    assert refused == fixed, f'refused {sorted(refused ^ fixed)} differently from the spec'
    assert bound == set(range(128)) - fixed
