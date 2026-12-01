#!/usr/bin/env python3
"""hx_memread.py - bytes of the running HX Stomp's memory, from a test build with HX_MEM_READ=1 (tools/features/mem_read.py).

Each request is one command (0x50) on HX Edit's editor service, so HX Edit must be closed. The unit refuses addresses outside its
SDRAM, SRAMs and boot ROM (src/m4/mem_read.s). A snapshot holds Line 6's code and data and the unit's settings: keep it local,
never commit or send it.

  hx_memread.py read 0x28128260 4                 # hex to the terminal
  hx_memread.py dump 0x28000000 0x1000000 sd.bin  # a range to a file
  hx_memread.py snapshot DIR                      # every region of REGIONS into DIR/<base>.bin, with DIR/snapshot.json

The regions are read while the unit runs, each request a moment later than the one before, so a snapshot is not one instant:
what the UI task holds while it waits for input (a page on screen) stays put; audio and USB state move.
"""
import argparse
import functools
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hx_ctl  # noqa: E402
import usb_commands  # noqa: E402

CMD = usb_commands.by_feature()['mem_read']
MAX = 0x10000                       # bytes a request (src/m4/mem_read.s)
RX_WINDOW = 0x40000                 # the receive window offered: a reply never waits for a window update
REGIONS = (                         # (base, size, what): as src/m4/mem_read.s's ranges
    (0x28000000, 0x2000000, 'SDRAM'),          # 32 MB: ~86 s at the ~380 KB/s measured
    (0x10000000, 0x20000, 'local SRAM 1'),
    (0x10080000, 0x12000, 'local SRAM 2'),
    (0x10400000, 0x10000, 'boot ROM'),
    (0x20000000, 0x10000, 'AHB SRAM'),
)


def read(ctl, addr, n):
    """n bytes at addr, in requests of at most MAX."""
    out = bytearray()
    while len(out) < n:
        k = min(MAX, n - len(out))
        blob = ctl.ed.request(CMD, struct.pack('<II', addr + len(out), k), timeout=10)
        if not isinstance(blob, (bytes, bytearray)) or len(blob) != k:
            raise hx_ctl.HxError('mem read %#x+%#x: %r (a build without HX_MEM_READ=1?)' % (addr + len(out), k, blob)[:200])
        out += blob
    return bytes(out)


def snapshot(ctl, out_dir, regions=REGIONS, log=print):
    """Each region into out_dir/<base>.bin; out_dir/snapshot.json lists them with the seconds each took."""
    os.makedirs(out_dir, exist_ok=True)
    meta = {'taken': time.strftime('%Y-%m-%d %H:%M:%S'), 'regions': []}
    for base, size, what in regions:
        t = time.monotonic()
        data = read(ctl, base, size)
        dt = time.monotonic() - t
        name = '%08x.bin' % base
        with open(os.path.join(out_dir, name), 'wb') as f:
            f.write(data)
        meta['regions'].append({'base': base, 'size': size, 'what': what, 'file': name, 'seconds': round(dt, 2)})
        log('%-13s %#010x %8d bytes  %6.2f s  %.0f KB/s' % (what, base, size, dt, size / dt / 1024))
    with open(os.path.join(out_dir, 'snapshot.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    return meta


def connect(verbose=False):
    """An hx_ctl session for big replies: pyusb's libusb from libusb-package when installed (Windows), quiet reads, a big window."""
    try:
        import libusb_package
        import usb.backend.libusb1 as b
        b.get_backend = functools.partial(b.get_backend, find_library=libusb_package.find_library)
    except ImportError:
        pass
    import hx_dfu_reboot as hxu
    import hx_mirror
    hxu.RX_BUF = RX_WINDOW
    ctl = hx_ctl.HxCtl(verbose=verbose, timeout=10.0)
    if not verbose:
        hx_mirror.quiet_reads(ctl.link)
    return ctl


def main(argv=None):
    ap = argparse.ArgumentParser(description='Read the HX Stomp\'s memory over USB (a test build with HX_MEM_READ=1).')
    sub = ap.add_subparsers(dest='what', required=True)
    a = sub.add_parser('read')
    a.add_argument('addr', type=lambda s: int(s, 0))
    a.add_argument('n', type=lambda s: int(s, 0))
    a = sub.add_parser('dump')
    a.add_argument('addr', type=lambda s: int(s, 0))
    a.add_argument('n', type=lambda s: int(s, 0))
    a.add_argument('out')
    a = sub.add_parser('snapshot')
    a.add_argument('out_dir')
    ap.add_argument('-v', '--verbose', action='store_true')
    args = ap.parse_args(argv)
    ctl = connect(args.verbose)
    try:
        if args.what == 'read':
            print(read(ctl, args.addr, args.n).hex(' '))
        elif args.what == 'dump':
            t = time.monotonic()
            data = read(ctl, args.addr, args.n)
            with open(args.out, 'wb') as f:
                f.write(data)
            print('%d bytes in %.2f s' % (len(data), time.monotonic() - t))
        else:
            t = time.monotonic()
            snapshot(ctl, args.out_dir)
            print('snapshot in %.1f s' % (time.monotonic() - t))
    finally:
        ctl.close()


if __name__ == '__main__':
    try:
        main()
    except hx_ctl.HxError as e:
        sys.exit(f'hx_memread: {e}')
