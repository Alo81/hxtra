"""scenario.py [-f FILE] [--name RUN] [--out DIR] [--cols N] [STEPS]: a unit test scenario in one process, one USB session, and
one contact sheet of its screenshots (DIR/RUN/sheet.png, DIR by default build/scenarios; each also as DIR/RUN/NN_label.png).
Steps are separated by ';' (or one a line in FILE, '#' starting a comment). Needs a build with HX_USB_INPUT=1 and
HX_SCREEN_MIRROR=1, HX Edit closed, and pip install numpy pillow mido python-rtmidi pyusb (libusb-package on Windows: used when
present, as withusb.py does). `boot` runs HX_RAM_TOOL (default tools/hxf_ram.py; it needs its `boot` command) with
--stock HX_STOMP_STOCK.

  boot IMAGE [WRITES]     RAM-boot IMAGE (tools/hxf_ram.py boot, --writes WRITES, e.g. 1ee9f-1eeb3 for file 7; default ram),
                          then wait until the screen mirror answers (at most 240 s)
  up                      wait until the mirror answers (after a boot done elsewhere)
  press X | hold X [S] | turn knobN K | touch fsN      the controls, as tools/hx_input.py
  cc CC VAL [CH]          a MIDI CC (channel 1..16, default 1)
  learn KNOB CC VAL [CH]  KNOB held down, the CC sent, KNOB released (MIDI Learn)
  forget KNOB             ACTION held, KNOB clicked, ACTION released
  exp PEDAL POS           EXP 1/2 moved to POS 0..1 (key-queue class 6, as tools/unit/exp.py)
  wait S                  S seconds
  shot LABEL              a screenshot onto the sheet
  @MACRO                  a named step list (MACROS below)
"""
import argparse, functools, os, struct, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
hx_mirror = hi = None


def _usb():
    """hx_mirror and hx_input, with pyusb's libusb backend from libusb-package when it is installed (Windows)."""
    global hx_mirror, hi
    if hx_mirror is None:
        try:
            import libusb_package, usb.backend.libusb1 as b
            b.get_backend = functools.partial(b.get_backend, find_library=libusb_package.find_library)
        except ImportError:
            pass
        import hx_mirror as m, hx_input as i
        hx_mirror, hi = m, i

MACROS = {
    'gs': 'press page_left+page_right; press page_right; press knob2',     # Global Settings, at Ins/Outs (or where it was left)
    'mixer': '@gs; turn knob4 -1',                                         # the Mixer section's first page (from Ins/Outs)
    'mixer2': '@mixer; press page_right',                                  # its second page: MIDI Learn: Forget
    'mainl': '@mixer2; press page_right',                                  # the first drawn page, Main L
    'home': 'press view',
}
SETTLE = 0.5                # after each control step, as study/ui.sh waits
MIDI_PORT = os.environ.get('HX_MIDI_PORT', 'Line 6 HX Stomp 1')


def expand(text):
    out = []
    for raw in text.replace('\n', ';').split(';'):
        s = raw.split('#', 1)[0].strip()
        if not s:
            continue
        if s.startswith('@'):
            name = s[1:]
            if name not in MACROS:
                raise SystemExit(f'scenario: no macro @{name}: one of {", ".join(MACROS)}')
            out += expand(MACROS[name])
        else:
            out.append(s)
    return out


class Unit:
    def __init__(self):
        self.m = self.inp = self.midi = None

    def connect(self, timeout=240):
        """Opens the session (closing one already open) once the screen mirror answers -> the seconds it took."""
        _usb()
        self.close()
        t0 = time.monotonic()
        while True:
            try:
                self.m = hx_mirror.Mirror()
                if self.frame(tries=3) is not None:
                    self.inp = hi.Input(self.m.ctl)
                    return time.monotonic() - t0
            except Exception as e:      # not up yet: no device, no editor service, no frame
                last = e
                self.close()
            if time.monotonic() - t0 > timeout:
                raise SystemExit(f'scenario: the unit did not answer in {timeout} s ({last!r})')
            time.sleep(4)

    def frame(self, tries=5):
        for _ in range(tries):
            f = self.m.frame()
            if f is not None:
                return f
            time.sleep(0.2)
        return None

    def close(self):
        if self.m is not None:
            try:
                self.m.close()
            except Exception:
                pass
        self.m = self.inp = None

    def cc(self, cc, value, ch=1):
        if self.midi is None:
            import mido
            self.midi = mido.open_output(MIDI_PORT)
        import mido
        self.midi.send(mido.Message('control_change', channel=ch - 1, control=cc, value=value))
        time.sleep(0.05)


def boot(unit, image, writes='ram'):
    unit.close()
    stock = os.environ.get('HX_STOMP_STOCK')
    if not stock:
        raise SystemExit('scenario: boot needs HX_STOMP_STOCK, the stock .hxf the unit holds')
    tool = os.environ.get('HX_RAM_TOOL', os.path.join(TOOLS, 'hxf_ram.py'))
    cmd = [sys.executable, os.path.join(HERE, 'withusb.py'), tool, 'boot', os.path.abspath(image), '--stock', stock,
           '--writes', writes]
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH'} | {'PYTHONUTF8': '1'}
    r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    last = (r.stdout + r.stderr).strip().splitlines()[-1:] or ['']
    if r.returncode or 'started' not in last[0]:
        raise SystemExit(f'scenario: boot failed: {(r.stdout + r.stderr)[-800:]}')
    time.sleep(15)                  # the loader leaving USB and the app starting
    return f'{last[0]} (up after {unit.connect() + 15:.0f} s)'


def sheet(shots, path, cols):
    from PIL import Image, ImageDraw, ImageFont
    w, h, lab = 320, 240, 22
    font = ImageFont.load_default(size=15)
    rows = (len(shots) + cols - 1) // cols
    img = Image.new('RGB', (cols * (w + 6) + 6, rows * (h + lab + 6) + 6), (60, 60, 60))
    d = ImageDraw.Draw(img)
    for i, (label, rgb) in enumerate(shots):
        x, y = 6 + (i % cols) * (w + 6), 6 + (i // cols) * (h + lab + 6)
        d.text((x + 2, y + 2), f'{i + 1}. {label}', fill=(255, 220, 90), font=font)
        img.paste(Image.fromarray(rgb), (x, y + lab))
    img.save(path)


def run(unit, steps, out, shots, log=print):
    """Each step on unit (connected unless the first step is boot or up); each shot onto shots ([(label, rgb)]) and into out."""
    for s in steps:
        w = s.split()
        op, args = w[0], w[1:]
        note = ''
        if op == 'boot':
            note = boot(unit, *args)
        elif op == 'up':
            note = f'up after {unit.connect():.0f} s'
        elif op in ('press', 'touch'):
            getattr(unit.inp, op)(args[0])
            time.sleep(SETTLE)
        elif op == 'hold':
            unit.inp.hold(args[0], float(args[1]) if len(args) > 1 else 1.5)
            time.sleep(SETTLE)
        elif op == 'turn':
            unit.inp.turn(args[0], int(args[1]))
            time.sleep(SETTLE)
        elif op == 'cc':
            unit.cc(*map(int, args))
            time.sleep(SETTLE)
        elif op == 'learn':
            knob, rest = args[0], list(map(int, args[1:]))
            unit.inp.send(*hi.keys(knob, hi.PRESS))
            time.sleep(0.3)
            unit.cc(*rest)
            time.sleep(0.3)
            unit.inp.send(*hi.keys(knob, hi.RELEASE))
            time.sleep(SETTLE)
        elif op == 'forget':
            unit.inp.send(*hi.keys('action', hi.PRESS))
            time.sleep(0.3)
            unit.inp.press(args[0])
            time.sleep(0.3)
            unit.inp.send(*hi.keys('action', hi.RELEASE), *hi.keys('action', hi.RELEASED))
            time.sleep(SETTLE)
        elif op == 'exp':
            unit.inp.send(hi.event(6, int(args[0]) - 1, struct.unpack('<i', struct.pack('<f', float(args[1])))[0]))
            time.sleep(SETTLE)
        elif op == 'wait':
            time.sleep(float(args[0]))
        elif op == 'shot':
            time.sleep(0.3)
            f = unit.frame()
            if f is None:
                note = 'NO FRAME'
            else:
                label = ' '.join(args) or str(len(shots) + 1)
                shots.append((label, f))
                with open(os.path.join(out, f'{len(shots):02d}_{label.replace(" ", "_")[:30]}.png'), 'wb') as fh:
                    fh.write(hx_mirror.png(f))
        else:
            raise SystemExit(f'scenario: unknown step {s!r}')
        if note:
            log(f'{s}: {note}')


def connects_itself(steps):
    """Whether the first step opens the session itself (boot, up): then nothing connects before it, or USB opens twice."""
    return bool(steps) and steps[0].split()[0] in ('boot', 'up')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-f', '--file')
    ap.add_argument('--name', default=time.strftime('run_%H%M%S'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'build', 'scenarios'))
    ap.add_argument('--cols', type=int, default=4)
    ap.add_argument('steps', nargs='*')
    a = ap.parse_args()
    text = (open(a.file).read() + ';' if a.file else '') + ' '.join(a.steps)
    steps = expand(text)
    out = os.path.join(a.out, a.name)
    os.makedirs(out, exist_ok=True)
    unit, shots, t0 = Unit(), [], time.monotonic()
    if not connects_itself(steps):
        unit.connect(timeout=30)
    try:
        run(unit, steps, out, shots)
    finally:
        unit.close()
    if shots:
        sheet(shots, os.path.join(out, 'sheet.png'), min(a.cols, len(shots)))
        print(f'{len(steps)} steps, {len(shots)} shots in {time.monotonic() - t0:.0f} s: {os.path.abspath(os.path.join(out, "sheet.png"))}')
    else:
        print(f'{len(steps)} steps in {time.monotonic() - t0:.0f} s, no shots')


if __name__ == '__main__':
    main()
