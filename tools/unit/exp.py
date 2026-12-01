"""exp.py [--hold KNOB] PEDAL POSITION...: EXP PEDAL (1 or 2) moved to each POSITION (0..1), as key-queue class 6 events
(code 0 EXP 1, code 1 EXP 2, the position as a float), which the pedals' listener 0x28d947d0 takes; whether a real pedal's
driver queues the same events is not checked. With --hold, KNOB is held down from before the first move to after the last
(MIDI Learn: docs/research/features/mixer-screen.md). Needs a build with HX_USB_INPUT=1; on Windows run it through withusb.py."""
import argparse, os, struct, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import hx_ctl, hx_input as hi
ap = argparse.ArgumentParser()
ap.add_argument('--hold')
ap.add_argument('pedal', type=int, choices=(1, 2))
ap.add_argument('positions', type=float, nargs='+')
a = ap.parse_args()
ctl = hx_ctl.HxCtl().__enter__()
inp = hi.Input(ctl)
if a.hold:
    inp.send(*hi.keys(a.hold, hi.PRESS))
    time.sleep(0.3)
for x in a.positions:
    inp.send(hi.event(6, a.pedal - 1, struct.unpack('<i', struct.pack('<f', x))[0]))
    time.sleep(0.15)
if a.hold:
    time.sleep(0.3)
    inp.send(*hi.keys(a.hold, hi.RELEASE))
print('EXP', a.pedal, a.positions, 'held' if a.hold else '')
