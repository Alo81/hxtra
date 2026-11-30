"""prim_usage.py - offline study (docs/research/sharc/ddr2-speed.md, "Where internal RAM goes"): which DSP primitives each stock model uses, which only one model family uses, and where their code is.

python3 tools/sharc/prim_usage.py STOCK.hxf [family-substring ...]
"""
import sys, struct, collections, os
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'tools', 'sharc')]
import patch_amp as pa
import entry4_blob as e4b

stock = sys.argv[1]
fams = sys.argv[2:] or ['Vitriol']
l6, _ = pa.load_l6ia_from_any(stock)
_e = pa.l6ia.parse(l6)[2]; e2 = l6[_e['payload_off']:_e['payload_off'] + _e['payload_len']]
e3 = pa.parse_entry3_full(pa.get_entry_swapped(l6, 3))
e4b_ = pa.get_entry_swapped(l6, 4)
w4 = struct.unpack('<%dI' % (len(e4b_) // 4), e4b_)
b0 = e4b.blob(w4, 0)

# --- Entry 2: the registry rows and the LDR code blocks
w2 = struct.unpack('<%dI' % (len(e2) // 4), e2)
reg = {}
code_blocks = []      # (tag, addr, count) for instruction blocks
i = 384
SIZE = {5: lambda c: ((c + 1) & ~1) * 3 // 2, 4: lambda c: c, 3: lambda c: (c + 1) // 2, 6: lambda c: c * 2, 10: lambda c: c, 9: lambda c: c}
while i + 3 <= len(w2):
    tag, cnt, addr = w2[i:i + 3]
    if tag == 0:
        break
    if tag == 4 and addr == 0x200000:
        for k in range(0, cnt, 8):
            ent = w2[i + 3 + k: i + 3 + k + 8]
            reg[ent[0]] = {'row': 0x200000 + k, 'ctrl': ent[4], 'proc': ent[5], 'raw': ent}
    if tag in (5, 10, 9, 3, 4):
        code_blocks.append((tag, addr, cnt))
    i += 3 + SIZE.get(tag, lambda c: 0)(cnt)

def where(a):
    if a == 0:
        return 'none'
    if a >= 0x600000:
        return 'ddr2-visa'
    if a < 0x200000:
        return 'internal'
    return 'other'

# internal code size estimate: distance to the next internal process entry, bounded by the tag-5 block it sits in
internal_entries = sorted({r['proc'] for r in reg.values() if where(r['proc']) == 'internal'})
blocks5 = [(a, a + c) for t, a, c in code_blocks if t == 5]
def block_end(a):
    for s, e in blocks5:
        if s <= a < e:
            return e
    return None
def est_size(a):
    nxt = [x for x in internal_entries if x > a]
    end = block_end(a)
    cands = [x for x in ([nxt[0]] if nxt else []) + ([end] if end else [])]
    return (min(cands) - a) if cands else None

# --- usage: model -> primitive set
def expand(tid, seen=None):
    """leaf primitive ids under a composite (every member kind), or {tid} for a primitive"""
    seen = seen if seen is not None else set()
    if not (0x600000 <= tid < 0x601000):
        return {tid}
    if tid in seen:
        return set()
    seen.add(tid)
    c = e4b.parse_composite(b0, tid)
    out = set()
    if not c:
        return out
    for m in c['members']:
        t = m['type_id']
        if t in (0, 0xffffffff):
            continue
        out |= expand(t, seen)
    return out

root = {b0[b0[0xb] + 20 * k + 6] for k in range(b0[0xa])}
root_prims = set()
for t in root:
    root_prims |= expand(t)

models = collections.defaultdict(set)    # display name -> prims
mnames = collections.defaultdict(list)
for m in e3['models']:
    bi = m['blob_index']
    if not (0 < bi < len(e4b.directory(w4))):
        continue
    b = e4b.blob(w4, bi)
    prims = set()
    for slot, t, _, _ in e4b.nodes(b):
        if t in (0, 0xffffffff):
            continue
        prims |= expand(t)
    key = m['displayName'] or m['name']
    models[key] |= prims
    mnames[key].append((m['model_id'], bi, m['name']))

model_blobs = {b for v in mnames.values() for _, b, _ in v}
sys_prims = set(root_prims)
nsys = 0
for bi in range(1, len(e4b.directory(w4))):
    if bi in model_blobs:
        continue
    b = e4b.blob(w4, bi)
    if not b or b[0] != 3:
        continue
    nsys += 1
    for slot, t, _, _ in e4b.nodes(b):
        if t not in (0, 0xffffffff):
            sys_prims |= expand(t)
print(f'non-model blobs (the app graph and others): {nsys}, their primitives: {len(sys_prims - root_prims)} beyond the root graph')
root_prims = sys_prims
users = collections.defaultdict(set)
for k, ps in models.items():
    for p in ps:
        users[p].add(k)

def report(sel):
    fam = {k for k in models if any(s.lower() in k.lower() or any(s.lower() in n.lower() for _, _, n in mnames[k]) for s in sel)}
    print(f'\n=== family {sel}: {len(fam)} models')
    for k in sorted(fam):
        print(f'  {k:28s} ids/blobs {[(i, b) for i, b, _ in mnames[k]]}')
    used = set().union(*(models[k] for k in fam)) if fam else set()
    excl = sorted(p for p in used if users[p] <= fam and p not in root_prims)
    print(f'  primitives used: {len(used)}; used by no other model (nor the root graph): {len(excl)}')
    tot = 0
    for p in excl:
        r = reg.get(p)
        if not r:
            print(f'    {p:#06x}: not in the registry'); continue
        wh = where(r['proc']); sz = est_size(r['proc']) if wh == 'internal' else None
        if sz: tot += sz
        print(f'    {p:#06x}: process {r["proc"]:#08x} ({wh}{", ~%d instr" % sz if sz else ""}), ctrl {r["ctrl"]:#08x} ({where(r["ctrl"])})')
    print(f'  internal code of those, estimated: ~{tot} instructions (~{tot * 3 // 2} words)')

print(f'registry: {len(reg)} primitives; process code internal {sum(where(r["proc"]) == "internal" for r in reg.values())}, '
      f'DDR2 VISA {sum(where(r["proc"]) == "ddr2-visa" for r in reg.values())}, none {sum(r["proc"] == 0 for r in reg.values())}')
print(f'models (by display name): {len(models)}; root-graph primitives: {len(root_prims)}')
unused = sorted(p for p in reg if not users[p] and p not in root_prims)
ui = [p for p in unused if where(reg[p]['proc']) == 'internal']
print(f'registry primitives no model or system blob uses: {len(unused)} ({len(ui)} with internal code, ~{sum(est_size(reg[p]["proc"]) or 0 for p in ui)} instr est.)')

for f in fams:
    report([f])

# ranking: each model's exclusive internal code (what removing that one model alone frees)
rank = []
for k in models:
    ex = [p for p in models[k] if users[p] == {k} and p not in root_prims]
    sz = sum(est_size(reg[p]['proc']) or 0 for p in ex if p in reg and where(reg[p]['proc']) == 'internal')
    if sz:
        rank.append((sz, k, len(ex)))
rank.sort(reverse=True)
print('\n=== single models with the most exclusive internal code (est. instructions)')
for sz, k, n in rank[:25]:
    print(f'  {sz:6d}  {k}  ({n} primitives)')
print(f'  models with any exclusive internal code: {len(rank)}; total: {sum(r[0] for r in rank)} instructions')

# check: are DDR2 primitives ever used?
d = [p for p, r in reg.items() if where(r['proc']) == 'ddr2-visa']
print('\nddr2 prims used by some model:', sum(1 for p in d if users[p]), 'of', len(d))
print('sample registry rows:', [(hex(p), [hex(x) for x in reg[p]['raw']]) for p in d[:3]])
iu = [p for p, r in reg.items() if where(r['proc']) == 'internal']
print('internal process addresses range:', hex(min(reg[p]['proc'] for p in iu)), hex(max(reg[p]['proc'] for p in iu)))
import collections as C
print('by top hex digit:', C.Counter(hex(reg[p]['proc'] >> 16) for p in iu))
print('ddr2 ids:', sorted(hex(p) for p in d))
print('internal ids (min/max):', hex(min(iu)), hex(max(iu)))
