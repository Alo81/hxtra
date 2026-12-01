#!/usr/bin/env python3
"""capture.py NAME [STEPS] [options]: a memory snapshot of the unit at a state, for the snapshot emulator (tests/snapemu.py,
docs/research/m4/snapshot-emulator.md), in one command: RAM-boots an HX_MEM_READ image, runs tools/unit/scenario.py steps to
reach the state, takes a screenshot, reads every region of tools/hx_memread.py (the 32 MB SDRAM first: ~90 s), and writes
SNAPSHOTS/NAME/ with snapshot.json (image, build, flags, state, steps, region times), entry0.bin and symbols.json (the image's
Entry 0 and HXtra's placement record, so the snapshot still loads once the build is gone) and screen.png.

  capture.py home_preset78 "@home" --state "the Play view, preset 78"
  capture.py gs_midi "@gs; turn knob4 2" --state "Global Settings > MIDI/Tempo" HX_POLY_IDLE=1
  capture.py again "@mixer2" --image build/x.hxf --flags-from SNAPSHOTS/old   # an image built elsewhere
  capture.py here "" --no-boot                                                  # what the running image shows now

The image is this checkout's build with tools/snapshot_image.py DEFAULT_FLAGS (VAR=VALUE arguments add or override, VAR= drops),
built once per key of its sources: the emulator's `current` code is then the same build. Needs HX_STOMP_HXF (the build's stock
file), and for the boot HX_STOMP_STOCK (the stock image the unit holds) and HX_RAM_TOOL (a tools/hxf_ram.py with `boot`), as
scenario.py; HX Edit closed; no audio playing (the boot takes the unit off USB). Nothing is written to the card but what --writes
names (default ram: nothing). A snapshot holds Line 6's code and data and the unit's settings: it stays local, never committed.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..'))
import scenario  # noqa: E402
import snapshot_image as si  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('name', help='the snapshot folder under SNAPSHOTS (HX_SNAPSHOTS)')
    ap.add_argument('steps', nargs='?', default='', help="scenario.py steps after the boot, ';' between")
    ap.add_argument('flags', nargs='*', help='HX_VAR=VALUE over DEFAULT_FLAGS (HX_VAR= drops one)')
    ap.add_argument('--state', default='', help='what the unit shows, in words, for snapshot.json')
    ap.add_argument('--image', help='an .hxf built elsewhere (it needs HX_MEM_READ=1) instead of this checkout\'s build')
    ap.add_argument('--symbols', help="--image's placement record (HX_SYMBOLS); default IMAGE's .symbols.json")
    ap.add_argument('--writes', default='ram', help='hxf_ram.py --writes (default ram; 1ee9f-1eeb3: HXtra\'s file 7)')
    ap.add_argument('--no-boot', action='store_true', help='the image already running (--image or the build names it)')
    ap.add_argument('--out', help='the snapshots folder (default tools/snapshot_image.py snapshots_root())')
    ap.add_argument('--force', action='store_true', help='replace an existing snapshot NAME')
    a = ap.parse_args(argv)

    root = a.out or si.snapshots_root()
    if not root:
        raise SystemExit('capture: no snapshots folder (HX_SNAPSHOTS or --out)')
    out = os.path.join(root, a.name)
    if os.path.exists(os.path.join(out, 'snapshot.json')) and not a.force:
        raise SystemExit(f'capture: {out} holds a snapshot (--force replaces it)')

    t0 = time.monotonic()
    if a.image:
        image = os.path.abspath(a.image)
        symbols = a.symbols or os.path.splitext(image)[0] + '.symbols.json'
        flags, build = (si.parse_flags(a.flags) if a.flags else None), {'image': image}
    else:
        folder = si.build(si.parse_flags(a.flags), log=print)
        image, symbols = os.path.join(folder, 'image.hxf'), os.path.join(folder, 'symbols.json')
        build = json.load(open(os.path.join(folder, 'build.json')))
        flags = build['flags']
    if flags is not None and flags.get('HX_MEM_READ') != '1':
        raise SystemExit('capture: the image needs HX_MEM_READ=1 to be read')
    unpacked = si.extracted(image)

    steps = scenario.expand(a.steps)
    steps = (['up'] if a.no_boot else [f'boot {image} {a.writes}']) + steps + ['shot screen']
    os.makedirs(out, exist_ok=True)
    unit, shots = scenario.Unit(), []
    scenario._usb()
    import hx_dfu_reboot as hxu
    import hx_memread
    hxu.RX_BUF = hx_memread.RX_WINDOW
    log = []

    def note(s):
        print(s)
        log.append(s)
    try:
        scenario.run(unit, steps, out, shots, log=note)
        os.replace(os.path.join(out, f'{len(shots):02d}_screen.png'), os.path.join(out, 'screen.png'))
        t = time.monotonic()
        with unit.m.lock:
            meta = hx_memread.snapshot(unit.m._ctl, out)
        read_s = time.monotonic() - t
        after = unit.frame()
    finally:
        unit.close()
    if after is not None and shots and (after != shots[-1][1]).any():
        note('the screen changed while the memory was read (screen_after.png)')
        with open(os.path.join(out, 'screen_after.png'), 'wb') as f:
            f.write(scenario.hx_mirror.png(after))

    shutil.copyfile(os.path.join(unpacked, 'entry0_swapped.bin'), os.path.join(out, 'entry0.bin'))
    if os.path.exists(symbols):
        shutil.copyfile(symbols, os.path.join(out, 'symbols.json'))
    else:
        note(f'no placement record {symbols}: code="current" merges every byte as stock')
    meta.update(name=a.name, image=image, image_md5=hashlib.md5(open(image, 'rb').read()).hexdigest(), build=build,
                flags=flags, commit=build.get('commit'), state=a.state, steps=steps[1:-1], booted=not a.no_boot,
                writes=a.writes, entry0='entry0.bin', symbols='symbols.json' if os.path.exists(symbols) else None,
                screen='screen.png', notes=log, read_seconds=round(read_s, 1), seconds=round(time.monotonic() - t0, 1))
    with open(os.path.join(out, 'snapshot.json'), 'w') as f:
        json.dump(meta, f, indent=1)
    size = sum(r['size'] for r in meta['regions'])
    print(f'capture: {out}: {size / 2**20:.1f} MB read in {read_s:.0f} s, {meta["seconds"]:.0f} s in all; running {image}')


if __name__ == '__main__':
    main()
