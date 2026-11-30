"""wiring.py LO HI [COMP]: buffers in/out of the root members LO..HI; with COMP, that composite's members too."""
import sys, struct
sys.path[:0] = ['tools', 'tools/sharc', 'tests']
from firmware import stock_entry
import entry4_blob as eb
e4 = stock_entry(4)
w = struct.unpack('<%dI' % (len(e4) // 4), e4)
d = w[3]; ln, off = w[d], w[d + 1]
b0 = list(w[off: off + ln])
def show(recs, tag):
    for k, r in recs:
        ins = [b0[r[8] + j] for j in range(r[7])]
        outs = [b0[r[10] + j] for j in range(r[9])]
        ini = [b0[r[12] + j] for j in range(3 * r[11])] if r[11] < 16 else '?'
        print(f'{tag}{k} type {r[6]:#x} fl {r[4]} init {ini} in {ins} out {outs}')
n, at = b0[10], b0[11]
lo, hi = int(sys.argv[1]), int(sys.argv[2])
show([(k, b0[at + 20 * k: at + 20 * k + 20]) for k in range(lo, hi + 1)], 'm')
if len(sys.argv) > 3:
    cid = int(sys.argv[3], 16)
    t = b0[b0[0x10]:]
    e = t[7 * (cid - 0x600000): 7 * (cid - 0x600000) + 7]
    print(f'{cid:#x}: n_in {e[0]} n_out {e[1]} members {e[2]}')
    show([(k, b0[e[3] + 20 * k: e[3] + 20 * k + 20]) for k in range(e[2])], '  c')
