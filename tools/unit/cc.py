"""cc.py <cc> <value> [<cc> <value> ...] | sweep <cc> <from> <to> <hz>: MIDI CCs on channel 1 to the HX Stomp (pip install
mido python-rtmidi; HX_MIDI_PORT names the port, default "Line 6 HX Stomp 1", as Windows names it; list them with
python3 -c "import mido; print(mido.get_output_names())"). A fast sweep is a stress test: one at about 200 CCs a second hung
an early mixer build (docs/research/features/io-mixer.md)."""
import os, sys, time, mido
out = mido.open_output(os.environ.get('HX_MIDI_PORT', 'Line 6 HX Stomp 1'))
a = sys.argv[1:]
if a[0] == 'sweep':
    cc, lo, hi, hz = map(int, a[1:])
    step = 1 if hi >= lo else -1
    t = time.perf_counter()
    for v in range(lo, hi + step, step):
        out.send(mido.Message('control_change', channel=0, control=cc, value=v))
        time.sleep(1 / hz)
    print(f'{abs(hi - lo) + 1} CCs in {time.perf_counter() - t:.2f} s')
else:
    for cc, v in zip(a[::2], a[1::2]):
        out.send(mido.Message('control_change', channel=0, control=int(cc), value=int(v)))
        time.sleep(0.05)
