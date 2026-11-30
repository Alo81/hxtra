"""m4_elf.py: the HX Stomp's M4 application (Entry 0 of a stock .hxf) as an ARM ELF for Ghidra, objdump or gdb.

    python m4_elf.py STOCK.hxf OUT.elf

Each Entry 0 segment becomes a PT_LOAD; the RAM between them that the app uses but does not load (BSS, the Entry 8 window,
fonts, framebuffers, the stack: 0x2801a044..0x28d8fa80) a NOBITS section, so the decompiler sees RAM there. Symbols: every
upper-case constant in tools/*.py and every .equ in src/m4/*.s whose value is an M4 RAM or code address (odd values in the code
segment as Thumb functions, the rest as labels), named as in the repo. Contains Line 6 code: keep the output out of git."""
import os
import re
import struct
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, os.path.join(REPO, 'tools'))
import hxf_ram  # noqa: E402

CODE = (0x28d8fa80, 0x28e3fadc)
RAM_GAP = (0x2801a044, 0x28d8fa80)                    # BSS .. framebuffers and stack, below the code
SRAM_GAPS = ((0x10003580, 0x10080000), (0x10081004, 0x10092000), (0x2000c1f0, 0x20010000))
IN_M4 = re.compile(r'0x(?:2[08][0-9a-fA-F]{6}|100[0-9a-fA-F]{5}|2000[0-9a-fA-F]{4})$')


def harvest():
    """{(name, addr)} from the repo's constants."""
    out = set()
    py_line = re.compile(r'^\s*([A-Z][A-Z0-9_]*(?:\s*,\s*[A-Z][A-Z0-9_]*)*)\s*=\s*([^#\n]+)', re.M)
    for root, _, files in os.walk(os.path.join(REPO, 'tools')):
        for f in files:
            if not f.endswith('.py'):
                continue
            text = open(os.path.join(root, f), encoding='utf-8', errors='replace').read()
            for m in py_line.finditer(text):
                names = [n.strip() for n in m.group(1).split(',')]
                vals = [v.strip() for v in m.group(2).split(',')]
                if len(names) != len(vals):
                    continue
                for n, v in zip(names, vals):
                    if IN_M4.match(v):
                        out.add((n, int(v, 16)))
    equ = re.compile(r'^\s*\.equ\s+([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(0x[0-9a-fA-F]+)\s*$', re.M)
    for f in os.listdir(os.path.join(REPO, 'src', 'm4')):
        if f.endswith('.s'):
            for n, v in equ.findall(open(os.path.join(REPO, 'src', 'm4', f), encoding='utf-8', errors='replace').read()):
                if IN_M4.match(v):
                    out.add((n, int(v, 16)))
    return out


def symbols(segs):
    by_name = {}
    for n, a in harvest():
        by_name.setdefault(n, set()).add(a)
    syms = []
    for n, addrs in sorted(by_name.items()):
        for a in sorted(addrs):
            name = n if len(addrs) == 1 else f'{n}_{a:08x}'
            if CODE[0] <= a < CODE[1] and a & 1:
                syms.append((name, a, 2))                  # STT_FUNC, Thumb (bit 0 set)
            elif CODE[0] <= a < CODE[1]:
                syms.append((name, a, 0))                  # a site inside code
            else:
                syms.append((name, a, 1))                  # STT_OBJECT
    return syms


def write_elf(path, segs, entry, syms):
    secs = [(f'.seg{i}_{a:08x}', a, b, 'code' if a == CODE[0] else 'data') for i, (a, b) in enumerate(segs)]
    nobits = [('.ram_bss_fb', RAM_GAP[0], RAM_GAP[1] - RAM_GAP[0])]
    for lo, hi in SRAM_GAPS:
        if not any(a < hi and lo < a + len(b) for a, b in segs) and not any(s[1] < hi and lo < s[1] + s[2] for s in nobits):
            nobits.append((f'.sram_{lo:08x}', lo, hi - lo))
    shstr = bytearray(b'\0')

    def sname(s):
        off = len(shstr)
        shstr.extend(s.encode() + b'\0')
        return off

    strtab = bytearray(b'\0')
    symtab = bytearray(b'\0' * 16)
    allsec = [(n, a, len(b)) for n, a, b, _ in secs] + nobits
    def shndx(a):
        for k, (_, sa, n) in enumerate(allsec):
            if sa <= (a & ~1) < sa + n:
                return k + 1
        return 0xfff1                                      # SHN_ABS
    for k, (_, sa, _) in enumerate(allsec):                # ARM mapping symbols: $t (Thumb) at the code, local
        if sa == CODE[0]:
            strtab.extend(b'$t' + bytes(1))
            symtab += struct.pack('<IIIBBH', len(strtab) - 3, sa, 0, 0, 0, k + 1)
    n_local = len(symtab) // 16
    for n, a, kind in syms:
        no = len(strtab)
        strtab.extend(n.encode() + b'\0')
        stt = {0: 0, 1: 1, 2: 2}[kind]
        symtab += struct.pack('<IIIBBH', no, a, 0, (1 << 4) | stt, 0, shndx(a))   # STB_GLOBAL
    nph = len(secs) + len(nobits)
    off = 52 + 32 * nph
    body = bytearray()
    phdrs, shdrs = [], [b'\0' * 40]
    for n, a, b, kind in secs:
        fo = off + len(body)
        body += b
        body += b'\0' * (-len(body) % 4)
        flags = 5 if kind == 'code' else 7                 # R+X / R+W+X (data segments hold code at times)
        phdrs.append(struct.pack('<8I', 1, fo, a, a, len(b), len(b), flags, 4))
        shf = 0x6 if kind == 'code' else 0x7               # ALLOC|EXEC (+WRITE)
        shdrs.append(struct.pack('<10I', sname(n), 1, shf, a, fo, len(b), 0, 0, 4, 0))
    for n, a, size in nobits:
        phdrs.append(struct.pack('<8I', 1, off + len(body), a, a, 0, size, 6, 4))
        shdrs.append(struct.pack('<10I', sname(n), 8, 0x3, a, off + len(body), size, 0, 0, 4, 0))
    sym_name, str_name, shs_name = sname('.symtab'), sname('.strtab'), sname('.shstrtab')
    sym_off = off + len(body)
    body += symtab
    str_off = off + len(body)
    body += strtab
    shs_off = off + len(body)
    body += shstr
    body += b'\0' * (-len(body) % 4)
    str_idx = len(shdrs) + 1
    shdrs.append(struct.pack('<10I', sym_name, 2, 0, 0, sym_off, len(symtab), str_idx, n_local, 4, 16))
    shdrs.append(struct.pack('<10I', str_name, 3, 0, 0, str_off, len(strtab), 0, 0, 1, 0))
    shdrs.append(struct.pack('<10I', shs_name, 3, 0, 0, shs_off, len(shstr), 0, 0, 1, 0))
    sh_off = off + len(body)
    ident = b'\x7fELF\x01\x01\x01' + b'\0' * 9
    hdr = ident + struct.pack('<HHIIIIIHHHHHH', 2, 40, 1, entry, 52, sh_off, 0x05000400, 52, 32, nph, 40, len(shdrs),
                              len(shdrs) - 1)                  # EF_ARM_EABI_VER5 | EF_ARM_ABI_FLOAT_HARD
    with open(path, 'wb') as f:
        f.write(hdr + b''.join(phdrs) + body + b''.join(shdrs))
    return len(syms)


def main():
    hxf, out = sys.argv[1], sys.argv[2]
    segs, entry = hxf_ram.app_segments(hxf_ram.load(hxf)[0])
    n = write_elf(out, segs, entry, symbols(segs))
    print(f'{out}: {len(segs)} segments, entry {entry:#x}, {n} symbols')


if __name__ == '__main__':
    main()
