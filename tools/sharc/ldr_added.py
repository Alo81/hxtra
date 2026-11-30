"""ldr_added.py BUILT.hxf: the LDR blocks a build adds to Entry 2 after the stock ones, their internal-memory ranges, any
overlap between them, and the registry rows of the output writers and the gain (stock file from $HX_STOMP_HXF)."""
import os
import sys, struct
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'tools', 'sharc')]
import patch_amp as pa, nam_multi
def blocks(path):
    data = pa.load_l6ia_from_any(path)[0]
    e = pa.l6ia.parse(data)[2]
    raw = data[e['payload_off']: e['payload_off'] + e['payload_len']]
    w = struct.unpack('<%dI' % (len(raw) // 4), raw)
    size = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2, 6: lambda c: c * 2, 10: lambda c: c, 9: lambda c: c}
    i, out = 384, []
    while w[i] != 0:
        tag, cnt, addr = w[i:i + 3]; n = size.get(tag, lambda c: 0)(cnt)
        out.append((tag, cnt, addr, tuple(w[i + 3:i + 3 + n]))); i += 3 + n
    return out
def span(tag, cnt, addr):
    """normal-word range for internal memory"""
    if tag == 5:   # 48-bit PM
        if addr >= nam_multi.NW3 * 2 // 3 - 0x10000 and addr < 0xe6000:   # Block 3 PM 48-bit space
            lo = nam_multi.NW3 + (addr - nam_multi.NW3) * 3 // 2 if addr >= nam_multi.NW3 else None
        return ('pm48', addr, addr + cnt)
    return ('w', addr, addr + cnt)
stock = blocks(os.environ['HX_STOMP_HXF'])
new = blocks(sys.argv[1])
added = new[len(stock) - 0:] if new[:len(stock)] == stock else None
# find first divergence
k = next(i for i, (a, b) in enumerate(zip(stock, new)) if a != b) if any(a != b for a, b in zip(stock, new)) else len(stock)
print('stock blocks', len(stock), 'new', len(new), 'first diff at', k)
print('NW3', hex(nam_multi.NW3), 'B3', hex(nam_multi.B3))
def nw(pm): return nam_multi.NW3 + (pm - nam_multi.NW3) * 3 // 2
rng = []
for j, (tag, cnt, addr, body) in enumerate(new[k:], k):
    if tag == 5:
        lo, hi = (nw(addr), nw(addr + cnt + (cnt & 1))) if addr >= nam_multi.NW3 else (None, None)
        rng.append((j, 'PM48', addr, cnt, lo, hi))
    elif tag == 4:
        rng.append((j, 'DM32', addr, cnt, addr, addr + cnt))
    else:
        rng.append((j, f'tag{tag}', addr, cnt, None, None))
for r in rng:
    print(r[0], r[1], hex(r[2]), r[3], r[4] and hex(r[4]), r[5] and hex(r[5]))
print('--- overlaps among added internal-memory blocks (normal-word aliases)')
iv = [r for r in rng if r[4] is not None and r[4] >= 0xc0000]
for a in range(len(iv)):
    for b in range(a + 1, len(iv)):
        x, y = iv[a], iv[b]
        if x[4] < y[5] and y[4] < x[5]:
            print('OVERLAP', x, y)
# final registry rows
reg = {}
for tag, cnt, addr, body in new:
    if tag == 4 and 0x200000 <= addr < 0x200610:
        for o in range(0, cnt, 8):
            row = body[o:o + 8]
            reg[addr + o] = row
for pid in (0x2aa8, 0x2aaa, 0x2aab, 0x2aac, 0x80):
    hits = [(hex(a), [hex(x) for x in r]) for a, r in reg.items() if r and r[0] == pid]
    print(hex(pid), hits)
