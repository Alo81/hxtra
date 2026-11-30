#!/usr/bin/env python3
"""models.py: the unit's effect models as presets name them, read from the stock firmware itself (no model data in the repo):
  - Entry 0's static model table: each preset model ID (a block's body key 8, or 24.25), its symbolic name, its DSP cost;
  - Entry 0's UI Model Info Table (44-byte rows): byte 36 set marks the 15 models a preset stores as kind 24, without Trails;
  - Entry 3's model records: category and subcategory, display name, and the parameters in the order a preset stores them (name,
    type, range, default; presetParamCount where a model stores fewer than it has).
A preset block stores those values in that order, plus Trails last for the delays, reverbs and FX loops (kind 8 and 9). Its kind
(body key 9) follows the category (KIND); categories with more than one kind in the user's presets are listed in KIND_ALSO, and
a block copied from a preset that has the model is the surest. With $HX_MODEL_CATALOG (a local copy of the community
helix-model-catalog JSON, kept in local/ and never committed), `show` adds its notes for comparison.

    python3 tools/unit/models.py find delay                     # preset IDs, names, DSP cost
    python3 tools/unit/models.py show 505                       # one model's parameters, defaults and ranges
    python3 tools/unit/models.py block 505                      # a default block body (JSON) for hx_ctl presets
$HX_STOMP_HXF names the stock .hxf.
"""
import json
import math
import os
import re
import struct
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (os.path.dirname(_HERE), os.path.join(os.path.dirname(_HERE), 'sharc')) if p not in sys.path]

# body key 9 by Entry 3 category, as the user's 72 presets have it (2026-11-30, 142 models)
KIND = {'distortion': 1, 'dynamics': 1, 'eq': 1, 'filter': 1, 'modulation': 1, 'pitch': 1, 'synth': 1, 'volume': 1, 'wah': 1,
        'delay': 8, 'reverb': 8, 'fxloop': 9, 'cab': 15, 'preamp': 17, 'amp': 17, 'ir': 19, 'looper': 22,
        'cab_ir_interp': 31, 'send': 25, 'return': 2}
KIND_ALSO = {'amp': (18, 33), 'delay': (24,), 'dynamics': (24,), 'cab': (16,), 'ir': (20,), 'return': (3, 6), 'send': (29,),
             'cab_ir_interp': (32,)}
AMP_WITH_CAB = {'cab': 18, 'cab_ir_interp': 33}  # an amp block with a cab half (24.26): 18 a legacy cab's, 33 a 3.5 cab's
# Seen in the user's presets and not modelled here (copy a real block for these): a cab block's one more value (16), a dual
# cab's kind 16 and a dual 3.5 cab's 32, IRs' 20, Return 2's kind 3 and a stereo return's 6, a stereo send's 29, kind 24 on
# and the Noise Gate's one more value on a stock image (a built one has the fork's Input Sidechain in Entry 3).
KIND_FLAGGED = 24                                # UI Model Info Table byte 36 set: matched 545 of 545 blocks in the user's presets
KIND_BY_ID = {181: 1}                    # the fork's Metronome: no category in Entry 3 (block category 0x19)
TRAILS = {'delay', 'reverb', 'fxloop'}           # one more value, Trails, after the model's own
ENTRY_TYPE = {'looper': 7}                       # a block's entry type (key 19): 6, a looper's 7


def _bits(x, kind):
    """An Entry 3 float field as the parameter's type has it: 1 bool, 2 int (stored as its bits), 3 float."""
    if kind == 2:
        return struct.unpack('<i', struct.pack('<f', x))[0] if not math.isnan(x) else struct.unpack('<i', struct.pack('<f', x))[0]
    if kind == 1:
        return bool(x)
    return x


def load(path=None):
    """{preset model ID: model} from the stock .hxf (default $HX_STOMP_HXF)."""
    import patch_amp as pa
    path = path or os.environ['HX_STOMP_HXF']
    l6, _ = pa.load_l6ia_from_any(path)
    e3 = pa.parse_entry3_full(pa.get_entry_swapped(l6, 3))
    strings, recs = e3['strings'], {}
    for m in e3['models']:
        recs.setdefault(m['name'], m)
    e0 = bytearray(pa.get_entry_swapped(l6, 0))
    segs = pa._parse_e0_segments(e0)
    dev = pa.e0_device(segs)

    def at(va, n):
        return bytes(e0[pa._e0_vaddr_to_foff(segs, va, n):][:n])

    tab = struct.unpack('<I', at(dev.TAB1_BASE_PTRS[0], 4))[0]
    _, count = pa._decode_thumb_movw(at(dev.TAB1_CNT_INSN, 4))
    raw = at(tab, 12 * count)
    tab2 = struct.unpack('<I', at(dev.TAB2_BASE_PTR, 4))[0]
    _, count2 = pa._decode_thumb_movw(at(dev.TAB2_CNT_INSN, 4))
    raw2 = at(tab2, 44 * count2)
    flagged = {strings[struct.unpack_from('<I', raw2, 44 * i)[0]] for i in range(count2) if raw2[44 * i + 36]}
    out = {}
    for i in range(count):
        name_idx, pid, _, cost = struct.unpack_from('<IHHI', raw, 12 * i)
        name = strings[name_idx]
        r = recs.get(name, {})
        meta = r.get('meta') or {}
        params = [dict(name=p['name'], display=p.get('displayName'), type=p['type'],
                       min=_bits(p['min'], p['type']), max=_bits(p['max'], p['type']), default=_bits(p['default'], p['type']))
                  for p in r.get('params', [])]
        n = int(meta['presetParamCount']) if meta.get('presetParamCount') else len(params)
        out[pid] = dict(id=pid, name=name, display=meta.get('displayName') or r.get('displayName'), cost=cost,
                        category=meta.get('category'), subcategory=meta.get('subcategory'), params=params[:n],
                        flagged=name in flagged)
    return out


def block(m, values=None, enabled=True, cab=None):
    """A block entry (key 19 type, key 20 body) for model m with its default values (or values), as hx_ctl's preset JSON has
    it; an amp with cab (another model, a cab or 3.5 cab) as its cab half."""
    vals = list(values) if values is not None else [p['default'] for p in m['params']]
    if values is None and m['category'] in TRAILS and not m.get('flagged'):
        vals.append(False)
    kind = KIND_FLAGGED if m.get('flagged') else KIND_BY_ID.get(m['id'], KIND.get(m['category']))
    if cab is not None:
        assert m['category'] == 'amp', 'only an amp takes a cab half'
        kind = AMP_WITH_CAB[cab['category']]
    if kind is None:
        raise ValueError(f"{m['name']}: no kind known for category {m['category']!r}")
    if ENTRY_TYPE.get(m['category']) == 7:
        return {19: 7, 20: {8: m['id'], 9: kind, 10: enabled, 7: {2: len(vals), 3: len(vals), 4: vals}}}
    return {19: 6, 20: {24: {23: False, 25: m['id'], 26: cab['id'] if cab else -1}, 9: kind, 10: enabled,
                        11: {2: len(vals), 3: len(vals) - (kind in (8, 9, 15, 16)), 4: vals}, 12: {2: 0, 3: 0, 4: []}}}


def _catalog():
    path = os.environ.get('HX_MODEL_CATALOG')
    if not path or not os.path.exists(path):
        return {}
    return {c['symbolic_id']: c for c in json.load(open(path, encoding='utf-8'))['models']}


def main(argv):
    ms = load()
    if argv[:1] == ['find']:
        q = ' '.join(argv[1:]).lower()
        for m in sorted(ms.values(), key=lambda m: m['id']):
            if q in m['name'].lower() or q in (m['display'] or '').lower() or q == (m['category'] or ''):
                print(f"{m['id']:4d} {m['name']:42s} {m['display'] or '':24s} {m['category'] or '':12s} cost {m['cost']}")
    elif argv[:1] == ['show']:
        m = ms[int(argv[1])]
        print(f"{m['id']} {m['name']} ({m['display']}): {m['category']}/{m['subcategory']}, DSP cost {m['cost']}, "
              f"kind {KIND_FLAGGED if m['flagged'] else KIND.get(m['category'])}{' (also ' + str(KIND_ALSO[m['category']]) + ')' if m['category'] in KIND_ALSO else ''}")
        for i, p in enumerate(m['params']):
            print(f"  {i:2d} {p['name']:16s} {p['display'] or '':14s} type {p['type']} default {p['default']!r:10} "
                  f"range {p['min']!r}..{p['max']!r}")
        c = _catalog().get(m['name']) or _catalog().get(re.sub(r'(Mono|Stereo)$', '', m['name']))
        if c:
            print(f"  catalog: {c['helix_name']}, based on {c.get('based_on')}, {c['param_count']} params "
                  f"({', '.join(p['name'] for p in c['params'])})")
    elif argv[:1] == ['block']:
        print(json.dumps(block(ms[int(argv[1])])))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
