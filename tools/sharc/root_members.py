"""root_members.py LO HI: blob 0's root member list (the app's members), index, type, init params, in/out buffers."""
import sys, struct
sys.path[:0] = ['tools', 'tests']
from firmware import stock_entry
e4 = stock_entry(4)
w = struct.unpack('<%dI' % (len(e4) // 4), e4)
d = w[3]; ln, off = w[d], w[d + 1]
b0 = w[off: off + ln]
n, at = b0[10], b0[11]
lo, hi = int(sys.argv[1]), int(sys.argv[2])
for k in range(n):
    r = b0[at + 20 * k: at + 20 * k + 20]
    if lo <= k <= hi:
        ini = [b0[r[12] + j] for j in range(r[11])] if r[11] < 16 else '?'
        print(f'm{k} (slot {k+1}) type {r[6]:#x} flags {r[4]} init {ini} rec {[hex(x) for x in r[7:11]]} {[hex(x) for x in r[15:20]]}')
