"""app_members.py SLOT...: blob 0's root-graph member for each slot of the app model (Entry 3 model 0), and the app blob's
override for it, if any (stock file from $HX_STOMP_HXF). docs/research/sharc/registry.md, model-blobs.md."""
import os
import sys, struct
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'tools', 'sharc')]
import patch_amp as pa
data = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])[0]
info = pa.parse_entry3_full(pa.get_entry_swapped(data, 3))
app = info['models'][0]
e4 = pa.get_entry_swapped(data, 4)
w4 = struct.unpack('<%dI' % (len(e4) // 4), e4)
b = pa.entry4_blob.blob(w4, app['blob_index'])
root = b[b[2]: b[2] + 4]
over = {b[root[2] + 4 * k]: b[root[2] + 4 * k + 1] for k in range(root[3])}
b0 = pa.entry4_blob.blob(w4, 0)
n, at = b0[0xa], b0[0xb]
mem = [b0[at + 20 * k: at + 20 * k + 20] for k in range(n)]
for slot in map(int, sys.argv[1:]):
    m = mem[slot - 1]
    print(f'slot {slot:3} member {slot-1:3} type {m[6]:#x} override {over.get(slot, None) and hex(over[slot])}  rec {[hex(x) for x in m]}')
