#!/usr/bin/env python3
"""entry_count.py - a test image only (fork issue #6): which of up to 96 stock DSP entries run, and where. cold_count.py's
successor: an entry's first instruction can be anything movable, not only the compiled C's MODIFY(I7, -n), and the stubs assume
no register is free, so hand-written assembly and the 48-bit ISA code can be counted too.

Each hooked entry's first instruction(s), at least 3 parcels in VISA or one 48-bit ISA instruction, become a JUMP to its stub
in DDR2: CALL ec_hit, the moved instruction(s) re-assembled as 48-bit (one or two; NOPs pad to 4 instructions), and a JUMP back.
Four instructions a stub keeps Entry 2 inside its 512 KiB. ec_hit finds the entry from its return address (PCSTK), saves the
status (PUSH STS) and masks interrupts and SIMD (its save words are not reentrant), saves the registers it uses in fixed words
(L4 set to 0 while it indexes), counts the call in this window, sets the entry's bit in "called" and, inside a block's graph
(CC_FLAG, set by X_GSTART at io_mix.asm's xi_mix and cleared by X_BENCH), in "in a graph", and puts everything back.
Every 4,096 blocks (about 1.4 s) X_BENCH makes the "busy" mask: the entries called BUSY times or more in that window. Frame words
230..239 (drawn by the meter strip with MM_BENCH): 0 the windows since start, 1..3 called (entries 0..31, 32..63, 64..95),
4..6 in a graph, 7..9 busy in the last window.

    python3 tools/sharc/entry_count.py [ENTRY ...] > src/sharc/entry_count.asm      # (default: ENTRIES) then build with
    HX_DDR2_BENCH=1 HX_BENCH_ASM=src/sharc/entry_count.asm                           # tools/patch_usbmon.py reads //@@HOOKS
    python3 tools/unit/stripread.py bench --top SHOT.png | python3 tools/sharc/entry_count.py --read      # which ran

Not every entry can be hooked: plan() refuses a branch, a loop instruction or a PC-relative one among the moved instructions
(except a plain CALL, made absolute), and the caller must check that no moved instruction past the first is a branch target, a
loop's end or a delayed branch's slot (docs/research/sharc/ddr2-speed.md, round 4).
"""
import os
import re
import struct
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [p for p in (_HERE, os.path.dirname(_HERE)) if p not in sys.path]
import sasm  # noqa: E402
import visa_dis as vd  # noqa: E402

BUSY = 16               # calls in a 4,096-block window that make an entry "busy" (about 12 a second)
# round 4 (2026-11-30): every entry of the safe-cold set rounds 1-2 left uncounted that can be hooked, largest own body first
# (docs/research/sharc/ddr2-speed.md); not the start-up code (reset's CALL 0x8c181: it runs before DDR2 code can), nor 0x8c139
# (it writes SYSCTL)
ENTRIES = (0x17951f, 0x173d12, 0x174cea, 0x17468b, 0x173b1d, 0x1787c1, 0x8e29f, 0x8c51b, 0x177bfa, 0x1777f6, 0x1793e3,
           0x8c46c, 0x8dddf, 0x8c4d1, 0x179b35, 0x17537d, 0x1757ac, 0x178f97, 0x17497d, 0x178459, 0x176790, 0x8ebb5,
           0x1783d9, 0x1748c8, 0x173a0c, 0x174f6b, 0x174bd2, 0x1760ed, 0x177b87, 0x8ecd8, 0x174aac, 0x174638, 0x8c586,
           0x1739c7, 0x17400d, 0x8c59e, 0x178dbb, 0x8e3c7, 0x178df8, 0x173878, 0x175e24, 0x178e35, 0x174b8e, 0x173fdf,
           0x8c11a, 0x8eb99, 0x174112, 0x1738fe, 0x16ec5e, 0x16ead6, 0x8ebe4, 0x178d4c, 0x8cca0, 0x8ed0b, 0x174b0b,
           0x8ed15, 0x1742de, 0x175e91, 0x175ea9, 0x176308, 0x8c157, 0x174383, 0x178bd4, 0x174353, 0x174239, 0x178c7b,
           0x173fbf, 0x1762ee, 0x1762fb, 0x175e5b, 0x175e66, 0x1762c4, 0x8c46b)

FLOW = re.compile(r'\b(CALL|JUMP|CJUMP|RTS|RTI|DO|RFRAME|IDLE|EMUIDLE|LCNTR|CURLCNTR|LADDR|PCSTK|PCSTKP|PUSH|POP|FLUSH)\b|\(PC')
PLAIN_CALL = re.compile(r'^CALL (?:\(PC, )?(0x[0-9a-f]+)\)?$')


def _text(img, a):
    """(text, length in addresses) of the instruction at a: one 48-bit ISA instruction below 0x100000, VISA parcels above."""
    if a < 0x100000:
        return vd.isa_text(img.pm[a], a) or '??', 1
    d = vd.decode(img.sw, a)
    return d.text, len(d.parcels)


def _as48(text, a):
    """text re-assembled as one 48-bit instruction that decodes to the same text, or None."""
    m = PLAIN_CALL.match(text)
    if m:                                                   # a plain CALL: absolute, the return lands on the stub's next
        text = f'CALL {int(m.group(1), 16):#x}'
    try:
        cands = sasm.encode(text + ';')
    except Exception:
        return None
    for w in cands:
        if w >> 40 in (0x07,) and 'CALL' in text:           # not the PC-relative form
            continue
        if vd.isa_text(w, 0x200000) == text:
            return text
    return None


def plan(img, e):
    """(moved instructions as 48-bit text, addresses they take) for entry e, or (None, reason)."""
    moved, a, need = [], e, 1 if e < 0x100000 else 3
    while a - e < need:
        t, n = _text(img, a)
        if t.startswith('??'):
            return None, f'{a:#x} does not decode'
        if FLOW.search(t) and not (a == e and PLAIN_CALL.match(t)):
            return None, f'{a:#x} {t!r} cannot move'
        t48 = _as48(t, a)
        if t48 is None:
            return None, f'{a:#x} {t!r} does not re-assemble to itself'
        moved.append(t48)
        a += n
        if len(moved) > 2:
            return None, f'{e:#x}: more than two instructions to move'
        if PLAIN_CALL.match(t):
            if a - e < need:
                return None, f'{e:#x}: a CALL first, and too short'
    return moved, a - e


def asm(img, entries=ENTRIES):
    """The bench file: data, X_GSTART and X_BENCH in Block 3, the stubs in DDR2."""
    assert len(entries) <= 96
    hooks = []
    for e in entries:
        moved, n = plan(img, e)
        if moved is None:
            raise SystemExit(f'entry_count: {e:#x}: {n}')
        hooks.append((e, moved, n))
    out = ['// entry_count.asm - generated by tools/sharc/entry_count.py (a test image only)',
           '//@@HOOKS ' + ','.join(f'{e:#x}:{n}' for e, _, n in hooks),
           '//@@DATA',
           'CC_FLAG:  .space 1                      // not 0 from the input readers (xi_mix) to X_METER: in a block',
           'EC_SAVE:  .space 5                      // ec_hit saves R0, R1, R2, I4, L4 (interrupts masked)',
           'XG_R1:    .space 1                      // X_GSTART\'s save of R1',
           'EC_BLK:   .space 1                      // blocks in this window',
           'EC_CALL:  .space 3                      // called (sticky), a bit an entry',
           'EC_GRAPH: .space 3                      // called inside a block\'s graph (sticky)',
           'EC_WIN:   .space 96                     // calls this window',
           'EC_OUT:   .space 10                     // windows, called, in a graph, busy',
           '//@@CODE',
           'X_GSTART:                               // at every input reader call: CC_FLAG = EMUCLK the first time in a block',
           '    PUSH STS;',
           '    DM(XG_R1) = R1;                     // no stack: in process code I7 belongs to the dispatcher',
           '    R1 = DM(CC_FLAG);',
           '    R1 = PASS R1;',
           '    IF NE JUMP xg_x;',
           '    DM(CC_FLAG) = EMUCLK;',
           'xg_x:',
           '    R1 = DM(XG_R1);',
           '    POP STS;',
           '    RTS;',
           'X_BENCH:                                // at X_METER\'s end, each block: R0..R9, I1, I4, I5 free',
           '    R0 = 0;',
           '    DM(CC_FLAG) = R0;',
           '    R0 = DM(EC_BLK);',
           '    R0 = R0 + 1;',
           '    R1 = 4095;',
           '    R0 = R0 AND R1;',
           '    DM(EC_BLK) = R0;',
           '    IF NE JUMP ec_frames;',
           '    R0 = DM(EC_OUT);                    // a window\'s end',
           '    R0 = R0 + 1;',
           '    DM(EC_OUT) = R0;',
           '    I4 = EC_CALL;                       // called and in a graph: EC_CALL, EC_GRAPH -> words 1..6',
           '    I5 = EC_OUT + 1;',
           '    LCNTR = 6, DO ec_c UNTIL LCE;',
           '      R0 = DM(I4, 1);',
           'ec_c: DM(I5, 1) = R0;',
           '    I4 = EC_WIN;                        // busy -> words 7..9, and the window\'s counts back to 0',
           f'    R3 = {BUSY};',
           '    R5 = 0;',
           '    LCNTR = 3, DO ec_w UNTIL LCE;',
           '      R2 = 0;',
           '      R1 = 1;',
           '      LCNTR = 32, DO ec_b UNTIL LCE;',
           '        R0 = DM(0, I4);',
           '        COMP(R0, R3);',
           '        IF GE R2 = R2 OR R1;',
           '        R1 = LSHIFT R1 BY 1;',
           'ec_b:   DM(I4, 1) = R5;',
           '      R4 = PASS R2;',
           'ec_w: DM(I5, 1) = R4;',
           'ec_frames:',
           '    R8 = DM(FRAME_PTR);',
           '    I4 = R8;',
           '    CALL ec_frame;',
           '    R1 = DM(FRAME_STRIDE);',
           '    R8 = R8 + R1;',
           '    I4 = R8;',
           '    JUMP ec_frame;',
           'ec_frame:                               // I4 a frame buffer: EC_OUT into words 230..239 when it is a frame',
           '    R0 = DM(0, I4);', '    R1 = MAGIC;', '    COMP(R0, R1);', '    IF NE RTS;',
           '    R0 = DM(255, I4);', '    R1 = TRAIL;', '    COMP(R0, R1);', '    IF NE RTS;',
           '    R0 = I4;', '    R1 = 230;', '    R0 = R0 + R1;', '    I1 = R0;', '    I5 = EC_OUT;',
           '    LCNTR = 10, DO ec_b2 UNTIL LCE;', '      R0 = DM(I5, 1);', 'ec_b2: DM(I1, 1) = R0;', '    RTS;',
           '//@@DDR2',
           'ec_hit:                                 // from stub k (EC_S0 + 4k): its entry was called',
           '    PUSH STS;',
           '    BIT CLR MODE1 0x201000;             // IRPTEN, PEYEN',
           '    NOP;',
           '    DM(EC_SAVE + 0) = R0;',
           '    DM(EC_SAVE + 1) = R1;',
           '    DM(EC_SAVE + 2) = R2;',
           '    DM(EC_SAVE + 3) = I4;',
           '    DM(EC_SAVE + 4) = L4;',
           '    L4 = 0;',
           '    R0 = PCSTK;                         // EC_S0 + 4k + 1',
           '    R1 = EC_S0 + 1;',
           '    R0 = R0 - R1;',
           '    R0 = LSHIFT R0 BY -2;               // k',
           '    R1 = EC_WIN;',
           '    R1 = R0 + R1;',
           '    I4 = R1;',
           '    R1 = DM(0, I4);',
           '    R1 = R1 + 1;',
           '    DM(0, I4) = R1;',
           '    R1 = 31;',
           '    R1 = R0 AND R1;',
           '    R2 = 1;',
           '    R2 = LSHIFT R2 BY R1;               // the bit',
           '    R0 = LSHIFT R0 BY -5;               // the word',
           '    R1 = EC_CALL;',
           '    R1 = R0 + R1;',
           '    I4 = R1;',
           '    R1 = DM(0, I4);',
           '    R1 = R1 OR R2;',
           '    DM(0, I4) = R1;',
           '    R1 = DM(CC_FLAG);',
           '    R1 = PASS R1;',
           '    IF EQ JUMP eh_x;',
           '    R1 = EC_GRAPH;',
           '    R1 = R0 + R1;',
           '    I4 = R1;',
           '    R1 = DM(0, I4);',
           '    R1 = R1 OR R2;',
           '    DM(0, I4) = R1;',
           'eh_x:',
           '    L4 = DM(EC_SAVE + 4);',
           '    I4 = DM(EC_SAVE + 3);',
           '    R2 = DM(EC_SAVE + 2);',
           '    R1 = DM(EC_SAVE + 1);',
           '    R0 = DM(EC_SAVE + 0);',
           '    POP STS;',
           '    RTS;                                // (its pipeline refill puts the status back in effect first)']
    for k, (e, moved, n) in enumerate(hooks):
        out += [f'EC_S{k}:                                 // {e:#x}: {" / ".join(moved)}', '    CALL ec_hit;']
        out += [f'    {t};' for t in moved] + ['    NOP;'] * (2 - len(moved))
        out += [f'    JUMP {e + n:#x};']
    return '\n'.join(out) + '\n'


def entry_blocks(asm_text, syms):
    """LDR blocks putting a JUMP to each entry's stub over its first instruction(s), all laid on one copy first so that hooks side
    by side can't undo each other: tag 3 for VISA parcels (from an even parcel, an even count), tag 5 for 48-bit ISA (from an
    even address, an even count); the stock parcels or instructions around them kept."""
    img = vd.load()
    line = next(x for x in asm_text.splitlines() if x.startswith('//@@HOOKS '))
    sw, pm = {}, {}
    for k, item in enumerate(line.split()[1].split(',')):
        e = int(item.split(':')[0], 0)
        jump = [w for w in sasm.encode(f'JUMP {syms[f"EC_S{k}"]:#x};') if w >> 40 == 0x06][0]
        if e < 0x100000:
            assert e not in pm
            pm[e] = jump
        else:
            for i, p in enumerate((jump >> 32 & 0xffff, jump >> 16 & 0xffff, jump & 0xffff)):
                assert e + i not in sw, f'hooks overlap at {e + i:#x}'
                sw[e + i] = p
    out = []
    for changed, stock, tag in ((sw, img.sw, 3), (pm, img.pm, 5)):
        spans = []
        for a in sorted(changed):
            lo, hi = a & ~1, (a | 1) + 1                  # the even pair holding a
            if spans and lo <= spans[-1][1]:
                spans[-1][1] = max(spans[-1][1], hi)
            else:
                spans.append([lo, hi])
        for lo, hi in spans:
            vals = [changed.get(a, stock[a]) for a in range(lo, hi)]
            if tag == 3:
                out += [3, len(vals), lo] + [vals[i] << 16 | vals[i + 1] for i in range(0, len(vals), 2)]
            else:
                b = b''.join(v.to_bytes(6, 'little') for v in vals)
                out += [5, len(vals), lo] + list(struct.unpack(f'<{len(b) // 4}I', b))
    return out


def read(numbers, entries=ENTRIES):
    """The ten bench numbers -> (windows, {entry: (called, in a graph, busy)})."""
    win, masks = numbers[0], numbers[1:]
    got = {}
    for k, e in enumerate(entries):
        w, b = k >> 5, k & 31
        got[e] = tuple(bool((masks[3 * j + w] or 0) >> b & 1) for j in range(3))
    return win, got


if __name__ == '__main__':
    if sys.argv[1:2] == ['--read']:                     # stripread.py bench's output: five (a, b) pairs
        import ast
        txt = sys.stdin.read()
        pairs = ast.literal_eval(txt[txt.index("["):].strip())
        win, got = read([x for p in pairs for x in p])
        print('windows', win)
        for e, (c, g, b) in got.items():
            print(f'{e:#x} {"called" if c else "-":6s} {"graph" if g else "-":5s} {"busy" if b else "-"}')
    else:
        sys.stdout.write(asm(vd.load(), tuple(int(a, 0) for a in sys.argv[1:]) or ENTRIES))
