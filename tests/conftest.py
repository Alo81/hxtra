import os

# Before numpy loads: OpenBLAS reserves buffers per CPU thread, ~755 MB of commit per process on a 24-thread PC, so a
# 12-worker run held ~9 GB before a test ran. The tests do no multithreaded linear algebra. (1 thread: ~18 MB.)
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import json
import re
from pathlib import Path

import pytest

# Builds in tests pack their .hxf stored (zlib level 0): 9 s less each; the pins compare payload MD5s (hxf.payload_md5).
os.environ.setdefault("HX_ZLEVEL", "0")

import nam_lite


def nam_json(weights, slimmable=False, metadata=None, **layer):
    """A .nam file's text: a 3-channel A2 Lite WaveNet (made up, no capture in the repo)."""
    lc = {"channels": nam_lite.C, "kernel_sizes": list(nam_lite.nam_pack.KERNEL),
          "dilations": list(nam_lite.nam_pack.DILATION),
          "activation": [{"type": "LeakyReLU", "negative_slope": 0.01}] * 23, "gating_mode": ["none"] * 23,
          "bottleneck": nam_lite.C, "input_size": 1, "condition_size": 1,
          "head": {"bias": True, "kernel_size": 16, "out_channels": 1}, "head1x1": {"active": False},
          "layer1x1": {"active": True, "groups": 1}, "secondary_activation": [None] * 23, "slimmable": None}
    lc.update(layer)
    m = {"architecture": "WaveNet", "config": {"layers": [lc], "head": None, "head_scale": 0.02},
         "weights": list(weights), "sample_rate": 48000}
    if slimmable:
        big = {"architecture": "WaveNet", "config": {"layers": [dict(lc, channels=8, bottleneck=8)], "head": None,
                                                      "head_scale": 0.02}, "weights": [0.0]}
        m = {"architecture": "SlimmableContainer", "config": {"submodels": [{"model": big}, {"model": m}]}}
    if metadata is not None:
        m["metadata"] = metadata
    return json.dumps(m)


@pytest.fixture(scope="session")
def weights():
    return nam_lite.placeholder()


@pytest.fixture
def nam_file(tmp_path, weights):
    """make(weights=None, name="m.nam", **options) -> path of a .nam written from nam_json()."""
    def make(w=None, name="m.nam", **kw):
        p = tmp_path / name
        p.write_text(nam_json(weights if w is None else w, **kw))
        return p
    return make


@pytest.fixture
def m4emu():
    """tests/m4emu.py, or a skip without unicorn; importing it here rather than at the top keeps a file's other tests running."""
    pytest.importorskip("unicorn", reason="no unicorn (pip install unicorn)")
    import m4emu
    return m4emu


@pytest.fixture
def snapshot():
    """snapshot(name, code='current') -> a tests/snapemu.py Snap: the unit's memory snapshot name with this checkout's HXtra build
    overlaid (code='ran': the code it was taken with; or an .hxf). Skips without unicorn, the snapshot (local only: Line 6's
    data), the stock file or clang. Run such tests at -n 2 or less: each holds a snapshot (16-32 MB) in unicorn."""
    pytest.importorskip("unicorn", reason="no unicorn (pip install unicorn)")
    import snapemu
    return snapemu.load


def pytest_configure(config):
    """Under pytest -n (pytest-xdist, docs/tooling.md) each worker gets its own build.py intermediates folder,
    build/xdist-gwN: build.py's default, build/, is one folder, and two builds at once would overwrite each other."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker and not os.environ.get("HX_BUILD_DIR"):
        os.environ["HX_BUILD_DIR"] = str(Path(__file__).resolve().parent.parent / "build" / f"xdist-{worker}")


HEAVY = Path(__file__).with_name("heavy.txt")


@pytest.hookimpl(tryfirst=True)     # before -m deselects, so -m "not heavy" sees the marks
def pytest_collection_modifyitems(config, items):
    """Tests listed in tests/heavy.txt (2 s or more each: whole builds, long emulations) get the heavy mark: a working run
    skips them with -m "not heavy" (~1/4 of the suite's time), the full suite before a push runs them. Upstream NAM A2
    Lite tests (marked nam) are skipped unless the -m expression names nam, e.g. pytest -m nam."""
    heavy = {s.strip() for s in HEAVY.read_text(encoding="utf-8").splitlines() if s.strip() and not s.startswith("#")}
    for item in items:
        if item.nodeid.split("[")[0] in heavy:
            item.add_marker(pytest.mark.heavy)
    if re.search(r"\bnam\b", config.getoption("markexpr") or ""):
        return
    skip = pytest.mark.skip(reason="upstream NAM test: run with -m nam")
    for item in items:
        if "nam" in item.keywords:
            item.add_marker(skip)
