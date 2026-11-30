"""pmap_trace.py BLOB SLOT...: follow each slot's input node forward through blob BLOB's parameter map to its writers."""
import sys, struct
sys.path[:0] = ['tools', 'tests']
from firmware import stock_entry
e4 = stock_entry(4)
w = struct.unpack('<%dI' % (len(e4) // 4), e4)
d = w[3]; bi = int(sys.argv[1])
ln, off = w[d + 2 * bi], w[d + 2 * bi + 1]
b = w[off: off + ln]
po, pl = b[6], b[7]
pm = b[po: po + pl]
a, c, dd = pm[0], pm[4], pm[6]
nA, nB, nC, nD = pm[18:22]
nodes = [pm[a + 10 * k: a + 10 * k + 10] for k in range(nA)]
edges = [pm[c + 4 * k: c + 4 * k + 4] for k in range(nC)]
smap = [pm[dd + 4 * k: dd + 4 * k + 4] for k in range(nD)]
out = {}
for s, t, sp, tp in edges:
    out.setdefault(s, []).append((t, sp, tp))
def path(nd):
    p = pm[nd[0]]; n = b[p]
    return list(b[p + 1: p + 1 + n]), 'pid', pm[nd[0] + 1], pm[nd[0] + 2]
def desc(k):
    nd = nodes[k]
    op = nd[3]
    x = f'n{k} op {op:#x}'
    if op == 1:
        x += f' WRITE path {path(nd)}'
    elif op == 0x43:
        x += f' test=={struct.unpack("<f", struct.pack("<I", pm[nd[0]]))[0] if False else pm[nd[0]]:#x}'
    return x
def walk(k, depth, seen):
    for t, sp, tp in out.get(k, []):
        print('  ' * depth + f'-> port{sp}->{tp} ' + desc(t))
        if t not in seen and depth < 8:
            seen.add(t); walk(t, depth + 1, seen)
for slot in map(int, sys.argv[2:]):
    for nd_i, st, sl, _ in smap:
        if sl == slot:
            print(f'slot {slot}: ' + desc(nd_i))
            walk(nd_i, 1, {nd_i})
