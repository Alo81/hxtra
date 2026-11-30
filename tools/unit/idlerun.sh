# idlerun.sh PRESET...: with a src/sharc/idle_bench.asm image running and the meter strip showing at the top (a footswitch's
# Meters function, held), load each preset, wait WAIT seconds (default 7: four or more bench windows), and read the bench twice.
# Run from the repo root; PY and HX_WITHUSB as tools/unit/hx.sh. Each line: idle now, least / most, graph least / most /
# mean, block period least / most, windows, idle updates (docs/research/sharc/ddr2-speed.md).
PY=${PY:-python3}
_hx() { if [ -n "$HX_WITHUSB" ]; then $PY tools/unit/withusb.py "$@"; else $PY "$@"; fi; }
mkdir -p shots
for p in "$@"; do
  name=$(_hx tools/unit/preset.py load "$p" 2>&1 | tail -1 | cut -c1-80)
  sleep "${WAIT:-7}"
  for k in 1 2; do
    _hx tools/hx_mirror.py shot "shots/idle_${p}_$k.png" --scale 1 >/dev/null 2>&1
    echo "preset $p #$k: $($PY tools/unit/stripread.py bench --top "shots/idle_${p}_$k.png" | sed 's/^[^[]*//')   [$name]"
    sleep 3
  done
done
