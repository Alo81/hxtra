"""tone.py DBFS SECONDS [HZ] [L|R|LR] [--record]: a sine to the HX Stomp's USB 1/2 playback (sounddevice). With --record, it
records the Stomp's USB inputs at the same time and prints each channel's peak in dBFS over the middle half.

Never leave audio playing to the Stomp when it leaves USB (a RAM load, DFU, a power-cycle): on Windows, Line 6's driver can
crash the PC. pip install sounddevice numpy."""
import sys

import numpy as np
import sounddevice as sd


def device(kind):
    """The Stomp's device for kind 'input' or 'output'. On Windows MME is preferred (names cut to 31 characters: the input
    reads "Digital Audio Interface (Line 6")."""
    found = []
    for i, d in enumerate(sd.query_devices()):
        if d[f'max_{kind}_channels'] >= 2 and ('HX Stomp' in d['name'] or 'Line 6' in d['name']):
            found.append((sd.query_hostapis(d['hostapi'])['name'] != 'MME', i, d[f'max_{kind}_channels']))
    if not found:
        raise SystemExit(f'no HX Stomp {kind} device')
    _, i, n = min(found)
    return i, n


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '--record']
    if len(a) < 2:
        sys.exit(__doc__)
    dbfs, secs = float(a[0]), float(a[1])
    hz = float(a[2]) if len(a) > 2 else 440.0
    sides = a[3] if len(a) > 3 else 'LR'
    rate = 48000
    t = np.arange(int(rate * secs)) / rate
    x = (10 ** (dbfs / 20) * np.sin(2 * np.pi * hz * t)).astype(np.float32)
    out = np.zeros((len(x), 2), np.float32)
    if 'L' in sides:
        out[:, 0] = x
    if 'R' in sides:
        out[:, 1] = x
    oi, _ = device('output')
    if '--record' in sys.argv:
        ii, n = device('input')
        rec = sd.playrec(out, rate, channels=n, device=(ii, oi), dtype='float32')
        sd.wait()
        pk = np.max(np.abs(rec[len(rec) // 4: 3 * len(rec) // 4]), axis=0)
        print('USB in peaks dBFS:', ' '.join(f'{k + 1}:{20 * np.log10(p) if p > 0 else -999:6.1f}' for k, p in enumerate(pk)))
    else:
        sd.play(out, rate, device=oi)
        sd.wait()
