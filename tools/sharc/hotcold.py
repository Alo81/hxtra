"""hotcold.py: Entry 2's internal code split by what reaches it: from the registry's process pointers (word 5 of each row: the
per-block work), from its other pointers only (control and set-up), or from neither (the framework: executor, interrupts, boot,
preset load), following direct jumps, calls, CJUMPs and DO loop ends in visa_dis's disassembly. $HX_STOMP_HXF, $HX_REPO."""
import os
import re
import struct
import sys

REPO = os.environ.get('HX_REPO', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'tools', 'sharc')]
import visa_dis as vd  # noqa: E402
import patch_amp as pa  # noqa: E402
import l6ia  # noqa: E402

img = vd.load()
l6, _ = pa.load_l6ia_from_any(os.environ['HX_STOMP_HXF'])
e = l6ia.parse(l6)[2]
raw = l6[e['payload_off']:e['payload_off'] + e['payload_len']]
w = struct.unpack('<%dI' % (len(raw) // 4), raw[:len(raw) // 4 * 4])
rows = []
i = 384
while i + 3 <= len(w):
    tag, cnt, addr = w[i:i + 3]
    if tag == 0:
        break
    n = vd._WORDS.get(tag, lambda c: 0)(cnt)
    if tag == 4 and addr == 0x200000:
        rows = [w[i + 3 + k:i + 3 + k + 8] for k in range(0, cnt, 8)]
    i += 3 + n

INTERNAL_VISA = (0x13ac4a, 0x183138)


def internal(a):
    return a in img.pm or (INTERNAL_VISA[0] <= a < INTERNAL_VISA[1] and a in img.sw)


def insn(a):
    if a < 0x100000:
        if a not in img.pm:
            return None
        return (vd.isa_text(img.pm[a], a) or '??'), a + 1
    if a not in img.sw:
        return None
    ins = vd.decode(img.sw, a)
    return ins.text, a + len(ins.parcels)


TGT = re.compile(r'\b(CALL|JUMP|CJUMP)\s+(?:\(PC,\s*)?(0x[0-9a-fA-F]+|\d+)')
DO = re.compile(r'DO (0x[0-9a-fA-F]+|\d+) UNTIL')
END = re.compile(r'^(RTS|RTI)\b|^JUMP \((?!PC)')


def walk(roots):
    seen, stack = set(), [r for r in roots if r]
    while stack:
        a = stack.pop()
        while a not in seen:
            r = insn(a)
            if r is None:
                break
            seen.add(a)
            t, nxt = r
            cond = t.startswith('IF ')
            m = TGT.search(t)
            d = DO.search(t)
            if d:
                stack.append(int(d.group(1), 0))
            stop = False
            if m:
                stack.append(int(m.group(2), 0))
                stop = m.group(1) == 'JUMP' and not cond
            elif END.search(t) and not cond:
                stop = True
            if stop:
                if 'DB' in t:                       # the two delayed instructions run
                    for _ in range(2):
                        r2 = insn(nxt)
                        if r2 is None:
                            break
                        seen.add(nxt)
                        nxt = r2[1]
                break
            a = nxt
    return seen


def words(addrs):
    isa = sum(1 for a in addrs if a < 0x100000 and a in img.pm)
    vis = 0
    for a in addrs:
        if INTERNAL_VISA[0] <= a < INTERNAL_VISA[1]:
            vis += len(vd.decode(img.sw, a).parcels)
    return isa, vis, isa * 3 // 2 + vis // 2


procs = [r[5] for r in rows]
others = [x for r in rows for k, x in enumerate(r) if k in (1, 2, 3, 4, 6) and x > 0x80000]
hot = walk(procs)
cold = walk(others) - hot
all_internal = set(walk([]))
total_isa = sum(1 for a in img.pm if 0x8c100 <= a < 0x8ee97)
total_vis = sum(1 for a in img.sw if INTERNAL_VISA[0] <= a < INTERNAL_VISA[1])
hi, hv, hw = words({a for a in hot if internal(a)})
ci, cv, cw = words({a for a in cold if internal(a)})
print(f'registry rows: {len(rows)}; process pointers {len(set(procs))}, other pointers {len(set(others))}')
print(f'internal code: ISA {total_isa} instructions, VISA {total_vis} parcels = {total_isa * 3 // 2 + total_vis // 2} words')
print(f'hot (reached from process code):     ISA {hi:6d}  VISA parcels {hv:6d}  = {hw:6d} words')
print(f'cold (reached only from the others): ISA {ci:6d}  VISA parcels {cv:6d}  = {cw:6d} words')
print(f'neither (framework, not followed):   about {total_isa * 3 // 2 + total_vis // 2 - hw - cw} words')

# the interrupt vector table (the LDR's final block, 256 instructions at 0x8c000): reset -> 0x8ea4f; the others' handlers
RESET = 0x8ea4f
IRQS = [0x8ca98, 0x8caba, 0x8cacb, 0x8cadc, 0x8caed, 0x8cafe, 0x8cb0f, 0x8ea53, 0x8ed2e,
        0x17602e, 0x175f93, 0x17ab0a, 0x1762cf]           # 0x8ea53 is a dispatcher: R2 carries these four
hot2 = walk(procs + IRQS)
main = walk([RESET]) - hot2
cold2 = walk(others) - hot2 - main
h2 = words({a for a in hot2 if internal(a)})
m2 = words({a for a in main if internal(a)})
c2 = words({a for a in cold2 if internal(a)})
reached = hot2 | main | cold2
print('\nwith the interrupt vectors and reset:')
print(f'hot (process code and interrupt handlers): {h2[2]:6d} words (ISA {h2[0]}, VISA parcels {h2[1]})')
print(f'reset only (boot, the background loop):     {m2[2]:6d} words (ISA {m2[0]}, VISA parcels {m2[1]})')
print(f'control/set-up only:                        {c2[2]:6d} words')
print(f'reached by none:                            about {total_isa * 3 // 2 + total_vis // 2 - h2[2] - m2[2] - c2[2]} words')

# function pointers: a code address loaded as a constant by reached code is a root of the same kind; repeat to a fixpoint.
# Addresses in initialised data (tag 4) are counted apart: their users are unknown.
HEX = re.compile(r'0x[0-9a-fA-F]+')
CODE_ISA = (0x8c100, 0x8ee97)


def is_code(v):
    return (CODE_ISA[0] <= v < CODE_ISA[1] and v in img.pm) or (INTERNAL_VISA[0] <= v < INTERNAL_VISA[1] and v in img.sw)


def consts(addrs):
    out = set()
    for a in addrs:
        r = insn(a)
        if r is None or not re.search(r'= 0x|=0x', r[0]):
            continue
        if TGT.search(r[0]) or DO.search(r[0]):
            continue
        for h in HEX.findall(r[0]):
            v = int(h, 16)
            if is_code(v):
                out.add(v)
    return out


def closure(roots):
    seen, todo = set(), set(roots)
    while todo:
        new = walk(todo) - seen
        seen |= new
        todo = consts(new) - seen
    return seen


hot3 = closure(procs + IRQS)
main3 = closure([RESET]) - hot3
cold3 = closure(others) - hot3 - main3
data_ptrs = {v for a, v in img.dm.items() if is_code(v)}
tab3 = closure(data_ptrs) - hot3 - main3 - cold3
w3 = {k: words({a for a in v if internal(a)}) for k, v in (('hot', hot3), ('reset', main3), ('ctrl', cold3), ('table', tab3))}
print('\nwith code addresses loaded as constants followed (and data-table pointers apart):')
for k, (i_, v_, w_) in w3.items():
    print(f'  {k:6s} {w_:6d} words (ISA {i_}, VISA parcels {v_})')
print(f'  data words holding a code address: {len(data_ptrs)}')
print(f'  reached by none: about {total_isa * 3 // 2 + total_vis // 2 - sum(x[2] for x in w3.values())} words')

IND = re.compile(r'\b(CALL|CJUMP|JUMP) \((?!PC)|CJUMP \(')
for k, v in (('hot', hot3), ('reset', main3), ('ctrl', cold3), ('table', tab3)):
    sites = sorted(a for a in v if internal(a) and (lambda r: r and IND.search(r[0]) and not r[0].startswith('JUMP (M14'))(insn(a)))
    print(f'{k}: {len(sites)} indirect call sites', ' '.join(hex(a) for a in sites[:30]))

tab_all = closure(data_ptrs)
safe = (main3 | cold3) - hot3 - tab_all
sw_ = words({a for a in safe if internal(a)})
print(f'\nsafe cold (reset or control only, reached by no hot root and no data-table pointer): {sw_[2]} words (ISA {sw_[0]}, VISA parcels {sw_[1]})')
# the largest runs of safe-cold code, by contiguous address
runs, cur = [], None
for a in sorted(a for a in safe if internal(a)):
    if cur and a - cur[1] <= 3:
        cur[1] = a
    else:
        cur = [a, a]; runs.append(cur)
runs.sort(key=lambda r: r[1] - r[0], reverse=True)
print('largest runs:', ', '.join(f'{r[0]:#x}..{r[1]:#x}' for r in runs[:12]))
