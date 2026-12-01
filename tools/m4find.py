#!/usr/bin/env python3
"""m4find.py [--hxf FILE] WORD...: every place in the stock M4 application (entry 0) that holds each 32-bit little-endian word,
as addresses: a literal pool entry that loads a data address or a function pointer (bit 0 set for Thumb), or a table holding
it. Faster than a decompiler's cross-references for data the code reaches only through a pool. FILE defaults to HX_STOMP_HXF.
    python3 tools/m4find.py 0x28128204 0x28dcc721"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_amp as pa  # noqa: E402


def segments(e0):
    """[(file offset, address, length)] of entry 0's segments."""
    return [(fo, va, n) for _, fo, n, va, _ in pa._parse_e0_segments(e0)]


def find(e0, word):
    """The addresses holding word."""
    pat, out, i = struct.pack('<I', word), [], -1
    segs = segments(e0)
    while (i := e0.find(pat, i + 1)) >= 0:
        out += [va + i - fo for fo, va, n in segs if fo <= i < fo + n]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--hxf', default=os.environ.get('HX_STOMP_HXF'))
    ap.add_argument('words', nargs='+')
    a = ap.parse_args()
    if not a.hxf:
        raise SystemExit('m4find: give --hxf or set HX_STOMP_HXF (the stock HX Stomp .hxf)')
    e0 = bytes(pa.get_entry_swapped(pa.load_l6ia_from_any(a.hxf)[0], 0))
    for w in a.words:
        print(w, ' '.join(f'{h:#x}' for h in find(e0, int(w, 0))) or '-')


if __name__ == '__main__':
    main()
