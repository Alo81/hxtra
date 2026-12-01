#!/usr/bin/env python3
"""snapshot_image.py - the HXtra images the snapshot emulator (tests/snapemu.py) and the capture helper (tools/unit/capture.py)
run: this checkout's build with a snapshot's feature flags, made once and kept by a key of its sources, and an image's entries
unpacked once for the emulator's card and its code overlay.

  snapshot_image.py build [VAR=VALUE ...]   # the working tree with DEFAULT_FLAGS (VAR=VALUE adds or overrides; VAR= drops)
  snapshot_image.py key [VAR=VALUE ...]     # the cache key it would use

A build's folder (in the cache: SNAPSHOTS/.cache/build-KEY) holds image.hxf, symbols.json (where tools/patch_menu.py put HXtra's
modules and their symbols: HX_SYMBOLS) and build.log. The key is an MD5 of the flags and of every file under SOURCES, as the working
tree has them, committed or not: a change to the M4 code, the features or the build tools builds again; a change to the DSP
sources alone (src/sharc) does not, since the emulator runs the M4's code only. The images hold Line 6's code and data, like the
snapshots: the cache lives beside them, outside the repository.

The stock file is HX_STOMP_HXF (as the firmware tests), clang is found as tools/m4asm.py finds it. Builds run with HX_ZLEVEL=0
(stored .hxf) and HX_SYMBOLS; every other HX_ variable of the caller's environment is dropped, so a build is its flags alone.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# What build_spike.sh built the first snapshot with (the page5 set of build_img2.sh, HX_NAM_SLOTS=0 HX_WATCHDOG=1) and HX_MEM_READ
DEFAULT_FLAGS = {f: '1' for f in (
    'HX_BPM', 'HX_BREATHING_LINE', 'HX_CC_TAP', 'HX_CLICK', 'HX_DSP_METER', 'HX_FX_GATE', 'HX_GATE_SC', 'HX_GR', 'HX_LABEL_COLOR',
    'HX_LONG_PRESS', 'HX_MORE_SNAPSHOTS', 'HX_PRESET_COLOR', 'HX_REAL_NAMES', 'HX_TAP_COLOR', 'HX_TUNER', 'HX_USB_MONITOR',
    'HX_IO_MIX', 'HX_SCREEN_MIRROR', 'HX_USB_INPUT', 'HX_WATCHDOG', 'HX_MEM_READ')} | {'HX_NAM_SLOTS': '0'}
SOURCES = ('build.py', 'tools/*.py', 'tools/features/*.py', 'src/m4/**/*')
SNAPSHOTS = (os.environ.get('HX_SNAPSHOTS'), 'F:/repos/hxtra-work/snapshots', os.path.join(ROOT, '..', 'snapshots'))
BUILD_MINUTES = 15                  # a build lock older than this is a dead build's
KEEP_BUILDS = 6                     # the builds kept in the cache (~80 MB each with the entries unpacked: ~160 MB)


class Unavailable(Exception):
    """What a build needs is not here (no stock file, no clang, no snapshots folder): a test skips."""


def snapshots_root():
    """The snapshots' folder: HX_SNAPSHOTS, F:/repos/hxtra-work/snapshots, or ../snapshots beside the checkout (None: none)."""
    return next((b for b in SNAPSHOTS if b and os.path.isdir(b)), None)


def cache_dir():
    """Where images are built and unpacked: HX_SNAP_CACHE, else .cache in the snapshots' folder."""
    if os.environ.get('HX_SNAP_CACHE'):
        return os.environ['HX_SNAP_CACHE']
    base = snapshots_root()
    if base is None:
        raise Unavailable('no snapshots folder to build and unpack images in (HX_SNAPSHOTS, HX_SNAP_CACHE)')
    return os.path.join(base, '.cache')


def source_files(root=ROOT):
    out = set()
    for pat in SOURCES:
        out.update(p for p in glob.glob(os.path.join(root, pat), recursive=True) if os.path.isfile(p))
    return sorted(out, key=lambda p: os.path.relpath(p, root).replace(os.sep, '/'))


def key(flags, root=ROOT):
    """The MD5 of flags and of every source file's name and bytes."""
    h = hashlib.md5()
    for k in sorted(flags):
        h.update(f'{k}={flags[k]}\0'.encode())
    for p in source_files(root):
        if '__pycache__' in p:
            continue
        data = open(p, 'rb').read()
        h.update(f'{os.path.relpath(p, root).replace(os.sep, "/")}\0{len(data)}\0'.encode() + data)
    return h.hexdigest()


class Lock:
    """A folder made with mkdir: one build of a key at a time across processes (pytest -n workers, a capture)."""

    def __init__(self, path, wait=BUILD_MINUTES * 60):
        self.path, self.wait = path, wait

    def __enter__(self):
        t0 = time.monotonic()
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > BUILD_MINUTES * 60:
                        os.rmdir(self.path)
                        continue
                except OSError:
                    pass
                if time.monotonic() - t0 > self.wait:
                    raise TimeoutError(f'{self.path}: another build held it for {self.wait} s')
                time.sleep(1)

    def __exit__(self, *exc):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


def build_env(flags, out):
    env = {k: v for k, v in os.environ.items() if not k.startswith('HX_') and k != 'PYTHONPATH'}
    env.update(flags)
    env.update(HX_ZLEVEL='0', HX_SYMBOLS=os.path.join(out, 'symbols.json'), HX_BUILD_DIR=os.path.join(out, 'tmp'), PYTHONUTF8='1')
    for k in ('HX_CLANG',):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def stock():
    path = os.environ.get('HX_STOMP_HXF')
    if not path or not os.path.isfile(path):
        raise Unavailable('HX_STOMP_HXF (the stock 3.80 .hxf) is not set')
    return path


def build(flags=None, root=ROOT, log=None):
    """The folder of this checkout's build with flags (default DEFAULT_FLAGS): image.hxf, symbols.json, build.log; built once a key."""
    flags = dict(DEFAULT_FLAGS if flags is None else flags)
    k = key(flags, root)
    out = os.path.join(cache_dir(), f'build-{k}')
    if os.path.exists(os.path.join(out, 'done')):
        return out
    sys.path.insert(0, os.path.join(root, 'tools'))
    import m4asm
    if not os.path.exists(m4asm.CLANG):
        raise Unavailable(f'no clang to assemble the M4 modules ({m4asm.CLANG}; HX_CLANG names one)')
    src = stock()
    os.makedirs(cache_dir(), exist_ok=True)
    with Lock(out + '.lock'):
        if os.path.exists(os.path.join(out, 'done')):
            return out
        os.makedirs(os.path.join(out, 'tmp'), exist_ok=True)
        t = time.monotonic()
        (log or (lambda s: None))(f'snapshot_image: building {k} ({len(flags)} flags) ...')
        with open(os.path.join(out, 'build.log'), 'w') as f:
            r = subprocess.run([sys.executable, os.path.join(root, 'build.py'), src, '-o', os.path.join(out, 'image.hxf')],
                               cwd=root, env=build_env(flags, out), stdout=f, stderr=subprocess.STDOUT)
        if r.returncode or not os.path.exists(os.path.join(out, 'symbols.json')):
            raise RuntimeError(f'snapshot_image: the build failed: {os.path.join(out, "build.log")}')
        with open(os.path.join(out, 'build.json'), 'w') as f:
            json.dump({'key': k, 'flags': flags, 'seconds': round(time.monotonic() - t, 1), 'commit': commit(root),
                       'built': time.strftime('%Y-%m-%d %H:%M:%S')}, f, indent=1)
        shutil.rmtree(os.path.join(out, 'tmp'), ignore_errors=True)
        open(os.path.join(out, 'done'), 'w').close()
    prune()
    return out


def prune(keep=KEEP_BUILDS):
    """Removes all but the keep newest builds from the cache."""
    done = sorted(glob.glob(os.path.join(cache_dir(), 'build-*', 'done')), key=os.path.getmtime)
    for d in done[:-keep]:
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)


def commit(root=ROOT):
    """HEAD's short hash, '+' when the tree has changes to tracked files."""
    def git(*a):
        return subprocess.run(['git', *a], cwd=root, capture_output=True, text=True).stdout.strip()
    return git('rev-parse', '--short', 'HEAD') + ('+' if git('status', '--porcelain', '--untracked-files=no') else '')


_EXTRACT = r"""
import os, struct, sys
sys.path.insert(0, sys.argv[1])
import hxf_ram, patch_amp as pa
hxf, out = sys.argv[2], sys.argv[3]
for i, e in enumerate(hxf_ram.load(hxf)):
    open(os.path.join(out, 'entry%d.bin' % i), 'wb').write(e)
e0 = pa.get_entry_swapped(pa.load_l6ia_from_any(hxf)[0], 0)
open(os.path.join(out, 'entry0_swapped.bin'), 'wb').write(e0)
_, off, size, va, _ = pa._parse_e0_segments(e0)[-1]
open(os.path.join(out, 'code.bin'), 'wb').write(struct.pack('<I', va) + bytes(e0[off:off + size]))
open(os.path.join(out, 'done2'), 'w').write('')
"""


def extracted(hxf):
    """The folder of hxf's entries (entryN.bin, in the eMMC's form), its Entry 0 as tools/patch_amp.py reads it
    (entry0_swapped.bin) and Entry 0's code segment (code.bin: u32 address, bytes), unpacked once per image (by its MD5) into
    cache_dir() (a build's image into its build folder, which prune() removes with it). The unpacking runs in a child process:
    decompressing an image costs ~1 GB of memory that a process does not give back, which every pytest worker would otherwise hold."""
    if os.path.exists(os.path.join(os.path.dirname(hxf), 'build.json')):
        out = os.path.join(os.path.dirname(hxf), 'unpacked')
    else:
        out = os.path.join(cache_dir(), hashlib.md5(open(hxf, 'rb').read()).hexdigest())
    if not os.path.exists(os.path.join(out, 'done2')):
        os.makedirs(out, exist_ok=True)
        with Lock(out + '.lock'):
            if not os.path.exists(os.path.join(out, 'done2')):
                subprocess.run([sys.executable, '-c', _EXTRACT, os.path.join(ROOT, 'tools'), hxf, out], check=True,
                               env={k: v for k, v in os.environ.items() if k != 'PYTHONPATH'})
    return out


def segments(e0):
    """[(address, bytes)] of the loaded segments of an Entry 0 (as tools/patch_amp.py reads it)."""
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    import patch_amp as pa
    return [(va, bytes(e0[off:off + size])) for _, off, size, va, _ in pa._parse_e0_segments(e0)]


def parse_flags(args, base=None):
    flags = dict(DEFAULT_FLAGS if base is None else base)
    for a in args:
        k, eq, v = a.partition('=')
        if not eq or not k.startswith('HX_'):
            raise SystemExit(f'snapshot_image: {a!r} is not HX_VAR=VALUE')
        if v:
            flags[k] = v
        else:
            flags.pop(k, None)
    return flags


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=('build', 'key'))
    ap.add_argument('flags', nargs='*', help='HX_VAR=VALUE over DEFAULT_FLAGS (HX_VAR= drops one)')
    a = ap.parse_args(argv)
    flags = parse_flags(a.flags)
    if a.what == 'key':
        print(key(flags))
        return
    try:
        out = build(flags, log=print)
    except Unavailable as e:
        raise SystemExit(f'snapshot_image: {e}')
    print(os.path.join(out, 'image.hxf'))


if __name__ == '__main__':
    main()
