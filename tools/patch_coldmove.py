#!/usr/bin/env python3
"""patch_coldmove.py - HX_COLD_MOVE=1: a run of stock DSP code that never runs in audio time goes to DDR2, and its internal
words are free for the DSP features (tools/block3.py places code there).

usage: patch_coldmove.py <in .hxf | L6IA> <out .hxf | L6IA> [--donor stock.hxf]

The run, SPAN (0x8c462..0x8c5b1 in Block 0: 336 48-bit instructions, 504 words), is double-precision run-time code. Every
reference to it in Entry 2 is a 48-bit CALL (PC, ...) or CJUMP in the stock DDR2 control code (sites(): a sweep of all ISA words,
all VISA parcels and all data words, reachable or not: 245 sites to five entries); statically only the Grammatico GSG's control
function reaches one. docs/research/sharc/ddr2-speed.md, round 5: moved this way on the unit, nothing entered the old run in
boot, 81 presets and the control paths, and the GSG's output matched an image without the move to 0.1 dB.

  Entry 2: the run, copied word for word to COLD_DDR2 at the top of the DDR2 code room (tools/block3.py), its absolute
           addresses inside the run moved (each copied instruction checked to read as the old text, moved); the 245 sites
           rewritten in place in the stock DDR2 block that holds them, aimed at the copy (each checked to read as before, but
           for its target), so no new blocks for them; the run cut out of the stock block that loaded it (cut_pm: the block
           split in two, each part at an even count, so at most one stock word is kept at each end). The copy's 2,028 bytes
           less the cut's leave the move costing Entry 2 about 24 bytes. Block 0's freed words then load nothing until a
           feature's code goes there (tools/block3.py), as a block of its own.
"""
import argparse
import os
import re
import struct
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (SCRIPT_DIR, os.path.join(SCRIPT_DIR, 'sharc')) if p not in sys.path]

FLAG = 'HX_COLD_MOVE'
SPAN = (0x8c462, 0x8c5b1)
HEX = re.compile(r'0x[0-9a-f]+')
BRANCH = re.compile(r'^(CALL \(PC, |CJUMP )(0x[0-9a-f]+)\)?( \(DB\))?$')


def _in(v, span=SPAN):
    return span[0] <= v <= span[1]


def sites(img, span=SPAN):
    """{site: target} for every instruction outside span naming an address in it; raises on any reference that isn't a 48-bit
    CALL (PC, x) or CJUMP x in VISA code, or that sits in ISA code or data."""
    import visa_dis as vd        # here, not at the top: block3 (and the web build) import this module for FLAG and SPAN
    bad, out = [], {}
    for a, w in img.pm.items():
        if not _in(a, span) and any(_in(int(h, 16), span) for h in HEX.findall(vd.isa_text(w, a) or '')):
            bad.append((a, vd.isa_text(w, a)))
    for a, v in img.dm.items():
        if _in(v, span) or _in(v & 0xffffff, span):
            bad.append((a, f'data {v:#x}'))
    runs = []
    for k in sorted(img.sw):
        if runs and k == runs[-1][1] + 1:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    for s, e in runs:
        a = s
        while a <= e:
            try:
                d = vd.decode(img.sw, a)
            except Exception:
                a += 1
                continue
            if any(_in(int(h, 16), span) for h in HEX.findall(d.text)):
                m = BRANCH.match(d.text)
                if not m or len(d.parcels) != 3:
                    bad.append((a, d.text))
                else:
                    out[a] = int(m.group(2), 16)
            a += max(1, len(d.parcels))
    if bad:
        raise SystemExit('patch_coldmove: references it cannot re-aim: ' + '; '.join(f'{a:#x} {t}' for a, t in bad[:10]))
    return out


def entries(site_map):
    return sorted(set(site_map.values()))


def copy_words(img, new, span=SPAN):
    """The run's words for address new: absolute addresses inside the run moved; checked to disassemble as the old text with
    every address inside the run moved by new - span[0]."""
    import visa_dis as vd        # here, not at the top: block3 (and the web build) import this module for FLAG and SPAN
    d = new - span[0]
    shift = lambda t: HEX.sub(lambda m: f'{int(m.group(0), 16) + d:#x}' if _in(int(m.group(0), 16), span) else m.group(0), t)
    out = []
    for a in range(span[0], span[1] + 1):
        w, t = img.pm[a], vd.isa_text(img.pm[a], a) or '??'
        assert not t.startswith('??'), f'{a:#x} does not decode'
        if '(PC' not in t and any(_in(int(h, 16), span) for h in HEX.findall(t)):
            assert _in(w & 0xffffff, span), f'{a:#x} {t}: its address is not the low 24 bits'
            w = w & ~0xffffff | (w & 0xffffff) + d
        got = vd.isa_text(w, new + a - span[0])
        assert got == shift(t), f'{a:#x}: {t!r} copied reads {got!r}'
        out.append(w)
    return out


def aimed(img, site, target, to):
    """The three parcels of the 48-bit branch at site (to target) aimed at `to` instead; checked to read the same otherwise."""
    import visa_dis as vd        # here, not at the top: block3 (and the web build) import this module for FLAG and SPAN
    p = [img.sw[site + i] for i in range(3)]
    w = p[0] << 32 | p[1] << 16 | p[2]
    old = vd.decode(img.sw, site).text
    if old.startswith('CALL (PC'):
        w = w & ~0xffffff | (to - site) & 0xffffff
    else:
        assert w & 0xffffff == target, f'{site:#x} {old}'
        w = w & ~0xffffff | to
    new = [w >> 32 & 0xffff, w >> 16 & 0xffff, w & 0xffff]
    chk = dict(img.sw)
    chk.update({site + i: new[i] for i in range(3)})
    assert vd.decode(chk, site).text == old.replace(f'{target:#x}', f'{to:#x}'), (hex(site), old, vd.decode(chk, site).text)
    return new


def write_in_place(e2_raw, sw=None, pm=None):
    """Entry 2's raw payload with VISA parcels sw {address: parcel} and 48-bit words pm {address: word} written into the stock
    LDR blocks that load them (tag 3 or 10 for parcels, tag 5 for instructions; every block that covers the address), so the
    image grows by nothing. Raises if an address is only loaded by a fill (tags 1, 2) or not at all."""
    import visa_dis as vd        # here, not at the top: block3 (and the web build) import this module for FLAG and SPAN
    sw, pm = dict(sw or {}), dict(pm or {})
    w = list(struct.unpack('<%dI' % (len(e2_raw) // 4), e2_raw[:len(e2_raw) // 4 * 4]))
    done = set()
    i = 384
    while i + 3 <= len(w):
        tag, cnt, addr = w[i:i + 3]
        if tag == 0:
            break
        n = vd._WORDS.get(tag, lambda c: 0)(cnt)
        body = i + 3
        if tag == 3:
            for a, v in sw.items():
                k = a - addr
                if 0 <= k < cnt:
                    sh = 0 if k & 1 else 16
                    w[body + (k >> 1)] = w[body + (k >> 1)] & ~(0xffff << sh) | v << sh
                    done.add(('sw', a))
        elif tag == 10:
            for a, v in sw.items():
                k, half = divmod(a - vd.DDR_VISA, 2)
                k -= addr - 0x300000
                if a >= vd.DDR_VISA and 0 <= k < cnt:
                    sh = 16 * half
                    w[body + k] = w[body + k] & ~(0xffff << sh) | v << sh
                    done.add(('sw', a))
        elif tag == 5:
            hit = [(a, v) for a, v in pm.items() if 0 <= a - addr < cnt]
            if hit:
                b = bytearray(struct.pack('<%dI' % n, *w[body:body + n]))
                for a, v in hit:
                    b[6 * (a - addr):6 * (a - addr) + 6] = v.to_bytes(6, 'little')
                    done.add(('pm', a))
                w[body:body + n] = struct.unpack('<%dI' % n, bytes(b))
        i += 3 + n
    missing = [(k, hex(a)) for k, d in (('sw', sw), ('pm', pm)) for a in d if (k, a) not in done]
    if missing:
        raise SystemExit(f'patch_coldmove: no stock data block loads {missing[:8]}')
    return struct.pack('<%dI' % len(w), *w) + e2_raw[len(w) * 4:]


def cut_pm(e2_raw, lo, hi):
    """Entry 2's raw payload with 48-bit addresses [lo, hi) no longer loaded: the one stock tag-5 block holding them split
    into the part below and the part above, each widened to an even count (so neither needs a pad instruction)."""
    import patch_amp as pa
    import visa_dis as vd
    w = list(struct.unpack('<%dI' % (len(e2_raw) // 4), e2_raw[:len(e2_raw) // 4 * 4]))
    i = 384
    while i + 3 <= len(w):
        tag, cnt, addr = w[i:i + 3]
        assert tag != 0, f'no tag-5 block loads {lo:#x}..{hi:#x}'
        n = vd._WORDS.get(tag, lambda c: 0)(cnt)
        if tag == 5 and addr <= lo and hi <= addr + cnt:
            break
        i += 3 + n
    assert cnt % 2 == 0, 'an even block'
    b = struct.pack('<%dI' % n, *w[i + 3:i + 3 + n])
    ins = [int.from_bytes(b[6 * k:6 * k + 6], 'little') for k in range(cnt)]
    end, top = lo + ((lo - addr) & 1), hi - ((addr + cnt - hi) & 1)
    new = (pa.pack_init_l48(addr, ins[:end - addr]) if end > addr else []) +           (pa.pack_init_l48(top, ins[top - addr:]) if top < addr + cnt else [])
    w[i:i + 3 + n] = new
    return struct.pack('<%dI' % len(w), *w) + e2_raw[len(e2_raw) // 4 * 4:]


def applied(e2_raw, stock=None):
    """Whether Entry 2 (raw payload) has the move: its first site aimed at the copy."""
    import block3
    import visa_dis as vd
    stock = stock or vd.load()
    a, t = min(sites(stock).items())
    want = vd.decode(stock.sw, a).text.replace(f'{t:#x}', f'{block3.COLD_DDR2 + t - SPAN[0]:#x}')
    return vd.decode(vd.parse_entry2(e2_raw).sw, a).text == want


def patch_coldmove(l6ia_bytes, stock=None, log=print):
    """Entry 2 with the run copied to DDR2 and its sites aimed at the copy."""
    import visa_dis as vd        # here, not at the top: block3 (and the web build) import this module for FLAG and SPAN
    import block3
    import patch_amp as pa
    stock = stock or vd.load()
    entries2 = pa.l6ia.parse(l6ia_bytes)
    e2 = l6ia_bytes[entries2[2]['payload_off']: entries2[2]['payload_off'] + entries2[2]['payload_len']]
    now = vd.parse_entry2(e2)
    sm = sites(stock)
    new = block3.COLD_DDR2
    sw = {}
    for a, t in sm.items():
        assert [now.sw[a + i] for i in range(3)] == [stock.sw[a + i] for i in range(3)], f'site {a:#x} changed before this step'
        for i, v in enumerate(aimed(stock, a, t, new + t - SPAN[0])):
            sw[a + i] = v
    e2 = cut_pm(write_in_place(e2, sw=sw), *block3.B0)
    ldr = block3.ddr2_ldr(new, copy_words(stock, new))
    log(f'[+] Entry 2: {SPAN[0]:#x}..{SPAN[1]:#x} ({SPAN[1] - SPAN[0] + 1} instructions) moved to DDR2 {new:#x}; '
        f'{len(sm)} call sites to {len(entries(sm))} entries re-aimed in place; '
        f'the run cut from the stock block')
    out, _, _ = pa.l6ia.rebuild_archive(l6ia_bytes, {2: pa.l6ia.swap32(pa.inject_sharc_ldr_blocks(e2, ldr))})
    return out


def main():
    import patch_amp as pa
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input', help='.hxf or L6IA')
    ap.add_argument('output')
    ap.add_argument('--donor', help='Stock .hxf of the unit, when input is a raw L6IA and output a .hxf')
    a = ap.parse_args()
    data, is_hxf = pa.load_l6ia_from_any(a.input)
    pa.save_l6ia_to_any(patch_coldmove(data), a.output, donor_hxf=a.input if is_hxf else a.donor)
    print(f'[+] Wrote {a.output}')


if __name__ == '__main__':
    main()
