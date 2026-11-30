"""stripread.py bench|bars [--top] PNG...: read the I/O mixer's meter strip from screenshots taken at scale 1
(tools/hx_mirror.py shot X.png --scale 1).

  bench   a test image's ten bench numbers (frame words 230..239, drawn by src/m4/mixer_meter.s with MM_BENCH in place of the
          names and L bars): printed as five (top, bottom) pairs, words (0, 1), (2, 3) ... (8, 9)
  bars    each meter's lit length in px (IN, RTN, MAIN, SEND, PHONES; L and R)
--top: the strip at the top of the screen (a footswitch's Meters function); default: at the bottom (the Mixer pages)."""
import struct
import sys
import zlib

DIGITS = ((0x3E, 0x51, 0x49, 0x45, 0x3E), (0x00, 0x42, 0x7F, 0x40, 0x00), (0x42, 0x61, 0x51, 0x49, 0x46),
          (0x21, 0x41, 0x45, 0x4B, 0x31), (0x18, 0x14, 0x12, 0x7F, 0x10), (0x27, 0x45, 0x45, 0x45, 0x39),
          (0x3C, 0x4A, 0x49, 0x49, 0x30), (0x01, 0x71, 0x09, 0x05, 0x03), (0x36, 0x49, 0x49, 0x49, 0x36),
          (0x06, 0x49, 0x49, 0x29, 0x1E))       # the strip's 5x7 font


def load(path):
    """(bytes a pixel, rows) of a PNG (8-bit RGB or RGBA), with no imaging library."""
    d = open(path, 'rb').read()
    p, idat = 8, b''
    while p < len(d):
        n, = struct.unpack('>I', d[p:p + 4])
        t, c = d[p + 4:p + 8], d[p + 8:p + 8 + n]
        p += 12 + n
        if t == b'IHDR':
            w, h, bd, ct = struct.unpack('>IIBB', c[:10])
        if t == b'IDAT':
            idat += c
    raw = zlib.decompress(idat)
    bpp = {2: 3, 6: 4}[ct]
    stride, rows, prev = w * bpp + 1, [], bytearray(w * bpp)
    for y in range(h):
        f, line = raw[y * stride], bytearray(raw[y * stride + 1:(y + 1) * stride])
        for i in range(len(line)):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pp = a + b - c
                pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append(line)
        prev = line
    return bpp, rows


def number(rows, bpp, top, g):
    """The number drawn in meter group g's row starting at y = top, or None."""
    cols = []
    for c in range(60):
        x, b = 64 * g + 2 + c, 0
        for bit in range(7):
            if rows[top + bit][x * bpp] > 0x80:
                b |= 1 << bit
        cols.append(b)
    s = ''
    for k in range(10):
        glyph = tuple(cols[6 * k:6 * k + 5])
        if glyph not in DIGITS:
            break
        s += str(DIGITS.index(glyph))
    return int(s) if s else None


def bench(path, top=False):
    bpp, rows = load(path)
    y = 2 if top else 212
    return [(number(rows, bpp, y, g), number(rows, bpp, y + 9, g)) for g in range(5)]


def bars(path, top=False):
    bpp, rows = load(path)
    y0 = 0 if top else 210
    out = {}
    for g, name in enumerate(('IN', 'RTN', 'MAIN', 'SEND', 'PHONES')):
        for side, y in (('L', 14), ('R', 23)):
            n = 0
            for c in range(60):
                x = 64 * g + 2 + c
                px = tuple(rows[y0 + y][x * bpp:x * bpp + 3])
                if abs(px[0] - px[1]) + abs(px[1] - px[2]) > 40:      # coloured: lit
                    n = c + 1
            out[name + side] = n
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] not in ('bench', 'bars'):
        sys.exit(__doc__)
    top = '--top' in a
    for f in [x for x in a[1:] if x != '--top']:
        print(f, bench(f, top) if a[0] == 'bench' else ' '.join(f'{k}={v}' for k, v in bars(f, top).items()))
