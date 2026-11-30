"""prim_rank.py STOCK.hxf (tools/sharc): every internal-code primitive by estimated size, with how many models use it (prim_usage.py's data)."""
import sys, runpy, io, contextlib
sys.argv = [sys.argv[0], sys.argv[1], 'zzzz-none']
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    g = runpy.run_path(__file__.replace('prim_rank.py', 'prim_usage.py'), run_name='__main__')
reg, users, where, est_size, root = g['reg'], g['users'], g['where'], g['est_size'], g['root_prims']
rows = []
for p, r in reg.items():
    if where(r['proc']) != 'internal':
        continue
    sz = est_size(r['proc']) or 0
    rows.append((sz, p, r['proc'], len(users[p]), p in root, sorted(users[p])[:4]))
rows.sort(reverse=True)
tot = sum(r[0] for r in rows)
print(f'internal process code, estimated: {tot} instructions ({tot * 3 // 2} words) in {len(rows)} primitives')
print(f'used by the root graph: {sum(r[0] for r in rows if r[4])} instr; by 1..3 models only: {sum(r[0] for r in rows if not r[4] and 1 <= r[3] <= 3)}; by none: {sum(r[0] for r in rows if not r[4] and r[3] == 0)}')
for sz, p, proc, n, isroot, who in rows[:45]:
    print(f'{sz:6d}  {p:#06x} @{proc:#08x}  models {n:3d}{"  ROOT" if isroot else ""}  {", ".join(who)}')

# de-duplicated by process address, and the LDR's code blocks by kind
uniq = {}
for sz, p, proc, n, isroot, who in rows:
    u = uniq.setdefault(proc, [sz, 0, False])
    u[1] += n
    u[2] |= isroot
isa = {a: v for a, v in uniq.items() if a < 0x100000}
vis = {a: v for a, v in uniq.items() if a >= 0x100000}
print(f'\nunique process entries: ISA {len(isa)} ({sum(v[0] for v in isa.values())} instructions, '
      f'{sum(v[0] for v in isa.values()) * 3 // 2} words), internal VISA {len(vis)} ({sum(v[0] for v in vis.values())} parcels, '
      f'{sum(v[0] for v in vis.values()) // 2} words)')
blocks = g['code_blocks']
for tag, name, unit in ((5, 'ISA internal (tag 5)', 'instructions'), (3, 'VISA internal (tag 3)', 'parcels'), (10, 'VISA DDR2 (tag 10)', 'parcels')):
    bs = [(a, c) for t, a, c in blocks if t == tag]
    if bs:
        n = sum(c for a, c in bs)
        words = n * 3 // 2 if tag == 5 else n // 2
        print(f'{name}: {len(bs)} blocks, {n} {unit} = {words} words, {min(a for a, c in bs):#x}..{max(a + c for a, c in bs):#x}')
bs = [(a, c) for t, a, c in blocks if t == 3]
n = sum(c for a, c in bs)
print(f'VISA internal (tag 3): {len(bs)} blocks, {n} parcels = {n // 2} words, {min(a for a, c in bs):#x}..{max(a + c for a, c in bs):#x}')
d4 = [(a, c) for t, a, c in blocks if t == 4 and a < 0x200000]
print(f'internal data (tag 4): {len(d4)} blocks, {sum(c for a, c in d4)} words')
