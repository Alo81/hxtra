# Development tooling

This guide covers the tools for working on HXtra: what each is for, how to install it, and how to use it.
- To build the firmware, read [building.md](building.md).
- For every script in the repo and the build switches, read [research/tools.md](research/tools.md).

Never commit anything a tool writes from the stock firmware, such as a decompiled listing, a Ghidra project or an ELF.
That output is Line 6's code. Keep it under `local/`, which git ignores.

## At a glance

| Tool | Use it for | Needed for |
| --- | --- | --- |
| Python 3.10+ and `requirements-dev.txt` | `build.py`, every `tools/` script, the tests | everything |
| clang | assembling M4 code (`tools/m4asm.py`) | building most features, M4 tests |
| `tools/sharc/sasm.py`, `ssim.py`, `visa_dis.py` | assembling, simulating and disassembling SHARC (DSP) code | DSP features and research |
| `tests/m4emu.py` (unicorn) | running M4 code in tests | M4 features |
| pytest and **pytest-xdist** | the tests; `-n auto` runs them on every core | every change |
| **Ghidra** with **ghidra-sharc**, **PyGhidra**, `tools/ghidra-scripts/` | decompiling and cross-referencing the stock firmware, both the M4 (ARM) and the SHARC | reading code you have not mapped yet |
| **pyghidra-mcp** | giving Claude Code the Ghidra projects as tools | AI-assisted reverse engineering |
| GNU Arm binutils (`arm-none-eabi-objdump`, `readelf`) | quick M4 disassembly from the ELF `m4_elf.py` makes | optional |
| **GitHub CLI** (`gh`) | issues, pull requests, CI runs | optional |
| `tools/hxf_ram.py`, `tools/hx_mirror.py`, `tools/hx_input.py` | running a build from RAM, seeing the screen, pressing the controls | testing on a unit ([RAM_RUN.md](../RAM_RUN.md), [QA.md](../QA.md)) |

## Tests: parallel runs

Install the dev requirements, which include `pytest-xdist`:

```sh
pip install -r requirements-dev.txt
pytest -n auto                       # all tests, one worker a core; add HX_STOMP_HXF=... for the firmware tests
pytest -n auto -m "not firmware"     # without a stock file
```

A full run took 2 min 40 s with `-n 12` on a 16-core machine; serially, 11 min 46 s, with the same results.

How parallel builds stay apart:
- Under `-n`, `tests/conftest.py` gives each worker its own `build/xdist-gwN` through `HX_BUILD_DIR`.
- `build.py` writes its intermediate files to `$HX_BUILD_DIR` when it is set, and to `build/` otherwise.
- A test that starts `build.py` with a filtered environment must keep `HX_BUILD_DIR`, as `tests/test_gate.py` does. Otherwise
  two builds write the same `build/nam_lite_*.l6ia` and fail at random.

**Windows.** The whole suite passes on Windows too (checked 2026-11-30: 2,041 passed, 82 skipped). CI runs on Ubuntu
only, so keep tests portable:
- Read text with `read_text(encoding="utf-8")` or `open(..., encoding="utf-8")`. Windows' default is the ANSI code page,
  which can't decode the web page's UTF-8.
- Don't paste a path into Python source as a string: its backslashes would be read as escapes. Use
  `Path.as_posix()` or `repr()`.
- A program found on `PATH` has an extension on Windows (`clang.exe`), and `shutil.which` may give it in capitals.

## Ghidra: decompiling the stock firmware

Ghidra (NSA, Apache 2.0) decompiles code to C and keeps names, types and comments in a project. Ghidra's own ARM support
covers the M4 (the UI processor). For the SHARC (the DSP), the community extension
[ghidra-sharc](https://github.com/roblg/ghidra-sharc) adds the ADSP-214xx instruction set, VISA included, and a loader for
`.ldr` boot streams.

### What you get

| Project (under `local/ghidra/`) | Holds |
| --- | --- |
| `proj/hxstomp.gpr`, program `hxstomp_m4_3.80.0.elf` | The M4 app (Entry 0), auto-analyzed (see the list below) |
| `proj_dsp/hxstomp_dsp.gpr`, program `hxstomp_dsp_3.80.0.ldr` | The SHARC boot stream (Entry 2), with DDR2 code and function entries added (see the list below) |

The M4 project has:
- the repo's named addresses (constants in `tools/*.py` and `.equ`s in `src/m4/*.s`) as symbols;
- every LPC43xx peripheral register as a label, so the decompiler prints `LCD_UPBASE = x` rather than
  `*(0x40008010) = x`;
- the Cortex-M SysTick, NVIC, SCB and DWT registers.

The DSP project has:
- the DDR2 VISA code (LDR tag 10) mapped into code space at its short-word address, `0x600000`;
- a function at each of the 1,452 entries `tools/sharc/hotcold.py` finds: reset, the interrupt handlers, the registry's
  pointers, data-table pointers, and every call target reached from them. That's about 1,540 functions and 86,000
  instructions.
- **names from the firmware's own tables** (`tools/ghidra-scripts/dsp_names.py`). Each model (Entry 3) names its blob in
  Entry 4, which expands to primitives; each primitive's registry entry gives its init, control and process functions.
  - So about 620 functions are named after the primitive and the models that use it: `Reverb_2395_process`,
    `PolyChorus_2395_ctrl`, or `prim_9c4e_process` when the models share no name. The comment on each lists the models.
  - Plus reset, the interrupt handlers (`irq_0`..), and the entries research has measured (`poly_engine_1729d5`,
    `background_1766f7`, ...; see `KNOWN` in the script).
  - `python tools/ghidra-scripts/dsp_names.py STOCK.hxf` prints the table without Ghidra. `--apply` writes it into an
    existing project and keeps any name you gave by hand.
- **Checked against `visa_dis.py`:** all 85,848 decoded instructions agree on length: 10,684 ISA, 28,465 internal VISA and
  46,699 DDR2 VISA. The interrupt vector table is the rest, which `visa_dis` doesn't load.

**What's useful in each project.**
- On the M4, the decompiled C reads well.
- On the SHARC, the disassembly, cross-references and call graph are the main win. The C of compiled functions is
  usable: with the patch below, register saves are stack slots. The C still shows each call's pushes of the frame
  pointer and return address. Hand-written ISA kernels show `unaff_I0`-style inputs, and those are real: the block
  runner hands them their pointers in registers.

### Install

**Ghidra 12.2 needs JDK 25** (`application.java.min` in `Ghidra/application.properties`).

1. **Install the JDK and Ghidra.**
   - Use [Temurin 25](https://adoptium.net) and [Ghidra 12.2](https://github.com/NationalSecurityAgency/ghidra/releases).
   - Portable zips are enough; check their SHA-256s.
   - To use a JDK that isn't on `PATH`, set `JAVA_HOME_OVERRIDE` in Ghidra's `support/launch.properties`.
2. **Build ghidra-sharc for your Ghidra version.** Ghidra refuses an extension built for another version. The upstream
   releases stop at 12.1.4, and this repo's patch is needed in any case:
   ```sh
   git clone https://github.com/roblg/ghidra-sharc && cd ghidra-sharc     # tested at f4ebdfa
   git apply /path/to/hxtra/tools/ghidra-scripts/ghidra-sharc-hxstomp.patch
   GHIDRA_INSTALL_DIR=/path/to/ghidra_12.2_PUBLIC JAVA_HOME=/path/to/jdk-25 tools/build.sh
   tests/smoke.sh                                     # isa, ldr and visa: ok (it wants python3 on PATH)
   ```
   Then install `dist/ghidra_12.2_PUBLIC_*_SHARC.zip` with **File > Install Extensions**. Alternatively, unzip it into
   the user Extensions folder: on Windows, `%APPDATA%\ghidra\ghidra_12.2_PUBLIC\Extensions`.
   - **What the patch changes:**
     - **The loader.** Upstream reads LDR `INIT_L16` (VISA) blocks as consecutive little-endian parcels. Entry 2 packs two
       parcels into each 32-bit word, the high half first ([SHARC_VISA.md](research/SHARC_VISA.md)). Without the fix,
       every internal VISA instruction decodes as garbage.
     - **The compiler spec.** Compiled code calls with `CJUMP`, which sets the frame pointer `I6 = I7` and then pushes
       the caller's `I6` and the return address. The spec now states that `I6 = I7 + 2` on entry. Without it, every
       register a function saves at `DM(-n,I6)` shows up as an `unaff_` variable (21 of them in `background_175961`;
       now none).
     - **`smoke.sh`** ignores CRLF line endings, so the smoke tests pass on Windows.
   - The compiler spec is a plain data file, so changing it needs no rebuild: copy `data/languages/sharc214xx.cspec` over
     the installed extension's copy and restart Ghidra (and the MCP servers).
3. **GhidraSVD** ([source](https://github.com/antoniovazquezblanco/GhidraSVD)) is optional. It loads an SVD file from the
   GUI. Build it the same way: `GHIDRA_INSTALL_DIR=... ./gradlew buildExtension`. The setup script below applies the SVD
   without it.
4. **PyGhidra.** Install it into a venv from your Ghidra's own wheels, not from PyPI, plus the dev requirements:
   ```sh
   python -m venv local/ghidra/.venv
   local/ghidra/.venv/bin/pip install --no-index -f $GHIDRA_INSTALL_DIR/Ghidra/Features/PyGhidra/pypkg/dist pyghidra
   local/ghidra/.venv/bin/pip install -r requirements-dev.txt
   ```
5. **Get NXP's LPC43xx SVD** for the peripheral names:
   [cmsis-svd-data](https://github.com/cmsis-svd/cmsis-svd-data), `data/NXP/LPC43xx_43Sxx.svd`. Keep it in `local/ghidra/`.

### Build the projects

```sh
GHIDRA_INSTALL_DIR=/path/to/ghidra_12.2_PUBLIC local/ghidra/.venv/bin/python \
    tools/ghidra-scripts/setup_projects.py path/to/HX_Stomp_v3.80.0_0x103966115.hxf --svd local/ghidra/LPC43xx_43Sxx.svd
```

- This takes about 3 minutes. It writes `local/ghidra/proj` and `proj_dsp`; `$HX_GHIDRA_DIR` moves them.
- `--only m4` or `--only dsp` rebuilds one project.
- Re-running replaces a project, and with it every name you gave there.

### Use it

- **Interactively:** run `ghidraRun`, then **File > Open Project** and pick `local/ghidra/proj/hxstomp.gpr` (or
  `proj_dsp/hxstomp_dsp.gpr`).
- **From a shell:**
  ```sh
  PY=local/ghidra/.venv/bin/python
  $PY tools/ghidra-scripts/decomp.py 0x28d9f990               # M4: C of the function holding the address
  $PY tools/ghidra-scripts/decomp.py --callers 0x40008010     # who reads or writes it (here, the LCD's UPBASE)
  $PY tools/ghidra-scripts/decomp.py --dsp 0x175961           # SHARC, addresses as visa_dis.py prints them
  $PY tools/ghidra-scripts/decomp.py --name 0x28d9f990 lcd_set_upbase
  ```
  - SHARC addresses can be 48-bit ISA (`0x8c100..`), internal VISA short-word (`0x13ac4a..`) or DDR2 VISA (`0x600000..`).
  - `--name` saves the name into the project.

**One user at a time.** A Ghidra project has a single writer: the GUI, `decomp.py --name`, or an MCP server (below).
- While a project is open elsewhere, `decomp.py` reads a snapshot copy instead, and `--name` refuses to run.
- To work in the GUI while Claude Code has the MCP servers running, turn them off with `/mcp` first.

**Names you give live only in the project.**
- When you confirm something, write it into the matching research note, as for any finding
  ([conventions.md](research/conventions.md)).
- If a name is worth keeping as a symbol, add it as a constant to the tool that uses it; `m4_elf.py` picks it up the next
  time the project is built.

### Claude Code: pyghidra-mcp

[pyghidra-mcp](https://github.com/clearbluejar/pyghidra-mcp) serves a Ghidra project to an MCP client such as Claude Code.
It offers decompilation, cross-references, symbol search and renaming. Install it in its own venv:

```sh
python -m venv local/ghidra/.venv-mcp
local/ghidra/.venv-mcp/bin/pip install --no-index -f $GHIDRA_INSTALL_DIR/Ghidra/Features/PyGhidra/pypkg/dist pyghidra
local/ghidra/.venv-mcp/bin/pip install pyghidra-mcp==0.3.0
claude mcp add --scope local ghidra-m4  -e GHIDRA_INSTALL_DIR=$GHIDRA_INSTALL_DIR -- \
    $PWD/local/ghidra/.venv-mcp/bin/pyghidra-mcp --project-path $PWD/local/ghidra/proj/hxstomp.gpr
claude mcp add --scope local ghidra-dsp -e GHIDRA_INSTALL_DIR=$GHIDRA_INSTALL_DIR -- \
    $PWD/local/ghidra/.venv-mcp/bin/pyghidra-mcp --project-path $PWD/local/ghidra/proj_dsp/hxstomp_dsp.gpr
claude mcp list                         # both: Connected
```

`--scope local` keeps the servers in your own Claude Code config for this checkout, so no paths are committed. Each server
keeps its project open for the whole session; see "One user at a time" above.

## GitHub CLI

`gh` reads and updates issues, pull requests and CI runs from the terminal. Log in once with `gh auth login`. Examples:
- `gh issue view 6`
- `gh pr checks`
- `gh run view --log-failed`

## Windows notes

- **`PYTHONPATH`.** Some applications set a global `PYTHONPATH` that points into their own Python. SVP 4 is one: it points
  at its mpv folder. Native modules then fail to load with "Module use of python3xx.dll conflicts". Remove the variable,
  or run tools with it unset (`env -u PYTHONPATH ...`).
- **`python3`.** The build and the smoke tests call `python3`, which Windows Python doesn't install. Use a venv's
  `python`, or put a `python3` shim on `PATH`.
