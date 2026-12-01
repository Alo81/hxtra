#!/usr/bin/env python3
"""testpresets.py: the standard test presets, as files for the edit buffer (tools/hx_ctl.py load-preset FILE; nothing saved).

Each is base.json (tools/unit/presets/: an empty two-path preset, no footswitch or controller assignments, three plain
snapshots) with blocks from tools/unit/models.py, read from the firmware the unit runs: a built image, so that the fork's own
models (NAM A2 Lite 555, the Metronome 181) and knobs (the Noise Gate's Input Sidechain) are there.

    python3 tools/unit/testpresets.py list
    python3 tools/unit/testpresets.py build [NAME ...] --hxf build/IMAGE.hxf      # -> tools/unit/presets/NAME.json
    python3 tools/hx_ctl.py load-preset tools/unit/presets/NAME.json              # into the edit buffer, read back and checked

Saved presets, when a test needs one, go from the last bank backwards: 42C (index 125), 42B, 42A, 41C (tools/unit/README.md).
"""
import argparse
import json
import os
import struct
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (_HERE, os.path.dirname(_HERE)) if p not in sys.path]
import models  # noqa: E402
import hx_ctl  # noqa: E402

PRESETS_DIR = os.path.join(_HERE, 'presets')
A_SLOTS, B_SLOTS = range(1, 9), range(11, 19)        # entries of section 0's list: path A's 8 slots, path B's

# name: (what it is for, path A blocks, path B blocks); a block is a preset model ID, or (ID, {parameter name: value})
PRESETS = {
    'thru': ('nothing: the baseline for DSP use and idle', [], []),
    'poly': ('Poly Wham (575): the polyphonic pitch engine, its background work and the USB timeouts (ddr2-speed.md)',
             [575], []),
    'poly_pitch': ('Poly Pitch (573), the other Poly engine', [573], []),
    'poly_downtune': ('Poly Downtune (574): the Poly model in most heavy-background presets of the user', [574], []),
    'poly_off': ('Poly Wham (575), bypassed: does its background work run anyway?', [(575, {}, False)], []),
    'poly_downtune_off': ('Poly Downtune (574), bypassed', [(574, {}, False)], []),
    'looper_1sw': ('1 Switch Looper, stereo (505)', [505], []),
    'looper_shuffle': ('Shuffling Looper, stereo (617)', [617], []),
    'delays_reverb': ('long delays and a long reverb: DDR2 buffer traffic',
                      [(287, {'Left Time': 2.0, 'Right Time': 2.0, 'LeftFeedback': 0.7, 'RightFeedback': 0.7}),
                       (92, {'Time': 4.0, 'Feedback': 0.7}), ('REVERB_LONG', {'Decay': 1.0})], []),
    'nam_metronome': ('the fork: NAM A2 Lite twice (555, at most 2 slots) and the Metronome (181)', [555, 555, 181], []),
    'loop_gate_comp': ('the fork: FX Loop (its gate), Noise Gate (Input Sidechain), a compressor (the GR meter)',
                       ['FXLOOP', 'GATE', 'COMP'], []),
    'split_ab': ('both paths: a block on each, A and B', [297], [287]),
    'gsg': ('Grammatico GSG amp and preamp (778, 779): the one static path into the run DDR2 round 5 moves (primitive 0x836)',
            [778, 779], []),
    'comps': ('one compressor per core the GR meter wraps, its meter on: Deluxe (0x271a), Kinky (0x2710), LA Studio (0x2719)',
              [(119, {'GRThickness': 2}), (476, {'GRThickness': 2}), (120, {'GRThickness': 2})], []),
}


def _pick(ms, key):
    """Symbolic picks for models whose preset ID differs between firmware versions."""
    want = {'REVERB_LONG': 'HD2_ReverbGlitzStereo', 'FXLOOP': 'HD2_FXLoopMono1', 'GATE': 'HD2_GateNoiseGateMono',
            'COMP': 'HD2_CompressorLAStudioCompMono'}[key]
    return next(m for m in ms.values() if m['name'] == want)


def block_for(ms, item):
    """item: a model (preset ID or a _pick name), or (model, overrides), or (model, overrides, enabled)."""
    mid, over, on = (item, {}, True) if not isinstance(item, tuple) else (item + (True,))[:3]
    m = _pick(ms, mid) if isinstance(mid, str) else ms[mid]
    b = models.block(m, enabled=on)
    vals = (b[20][7] if b[19] == 7 else b[20][11])[4]
    names = [p['name'] for p in m['params']]
    for k, v in over.items():                        # floats as the unit stores them (float32), so read-backs match exactly
        vals[names.index(k)] = struct.unpack('<f', struct.pack('<f', v))[0] if isinstance(v, float) else v
    return b


def build(name, ms, base, usb56=False):
    """The preset; usb56: its Input block on USB 5/6 (a tone from the PC, tools/unit/tone.py), named NAME_usb56."""
    doc, a, b = PRESETS[name]
    sec = json.loads(json.dumps(base['preset']))
    grid = sec['0']['22']
    if usb56:
        grid[0]['20']['5'] = 6
        name += '_usb56'
    for i in list(A_SLOTS) + list(B_SLOTS):
        grid[i] = {'19': 8, '20': None}
    for slots, items in ((A_SLOTS, a), (B_SLOTS, b)):
        for i, item in zip(slots, items):
            grid[i] = hx_ctl.to_json(block_for(ms, item))
    return dict(name=name, doc=doc, magic=base['magic'], preset=sec)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('list', 'build'))
    ap.add_argument('names', nargs='*')
    ap.add_argument('--hxf', default=os.environ.get('HX_STOMP_HXF'), help='the firmware the unit runs (a built image)')
    ap.add_argument('--usb56', action='store_true', help='Input block on USB 5/6; writes NAME_usb56.json')
    a = ap.parse_args(argv)
    if a.cmd == 'list':
        for k, (doc, pa, pb) in PRESETS.items():
            print(f'{k:16s} {doc}')
        return 0
    ms = models.load(a.hxf)
    base = json.load(open(os.path.join(PRESETS_DIR, 'base.json'), encoding='utf-8'))
    for name in a.names or PRESETS:
        out = build(name, ms, base, a.usb56)
        path = os.path.join(PRESETS_DIR, out['name'] + '.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=1)
            f.write('\n')
        print(path)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
