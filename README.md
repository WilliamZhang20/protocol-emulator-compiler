# Spatial

A language, compiler and test runner for the spatial protocol chip. You wire
the chip's hardware tiles (timers, shifters, counters, logic cells, pins) into a
protocol, export what the host may call, and test it against simulated devices
on the real RTL.

```sh
cargo install --locked --path .   # from a checkout of this repository
spatial new hello && cd hello
spatial run --test
```

| Command | What it does |
| --- | --- |
| `spatial new NAME` | Create `NAME/main.spt` |
| `spatial check` | Check the program fits the chip |
| `spatial build` | Write the configuration vector, tests and interface to `target/` |
| `spatial run --test` | Build, then run every `test` in RTL simulation (`--test=NAME` for one) |
| `spatial family` | Compile every member of a protocol family (its `param` values) and classify each failure; `--test` also runs each member's tests |

Commands find the nearest `main.spt`, or take a file: `spatial run --test examples/spi.spt`.

## Backends

**The default backend uses verified CIRCT source IR and the Python fabric mapper** (`backend/`): it lowers the
program to hardware operations, places and routes them on the window-switch
ASIC, checks the configuration with an independent decoder, and runs tests at
the mesh pins. Its target is `mesh_3x5_A3H_win`; the simulation runner pins
window-switch RTL revision `4e46b44` (`src/backend/window.rs`).

- `spatial check` compiles and prints the placement.
- `spatial build` writes the configuration, test plan and host interface.
- `spatial run --test` builds, then runs the tests at the mesh pins.

A refusal names its class: `hardware` (proven by counting resources),
`compiler` (not lowered yet), or `routing` (no routing found; heuristic).

Build the CIRCT frontend against the CIRCT 1.164.0 release and point the
compiler at its shared library:

```sh
CIRCT_PREFIX=/path/to/firtool-1.164.0 OUT=/path/to/spatial-ir-tool backend/circt/build.sh
export SPATIAL_CIRCT_LIB=/path/to/libspatial_frontend.so
```

The library and Python interpreter must use compatible system libraries.

Running tests needs Python 3.10+, [uv](https://docs.astral.sh/uv/) (the
locked cocotb environment), git, make, and Icarus Verilog or Verilator. The
first run fetches the RTL into `~/.cache/spatial`. Options:

| Variable | Effect |
| --- | --- |
| `SPATIAL_PYTHON=/path/to/python3` | Choose the Python interpreter for the compiler backend |
| `SPATIAL_RTL_DIR=/path/to/protocol-emulator` | Use a local RTL checkout. It must contain `test/Makefile.mesh` |
| `SPATIAL_SIM=icarus` or `verilator` | Choose the simulator. Icarus is the default when installed |
| `SPATIAL_COCOTB_CONFIG=/path/to/cocotb-config` | Use your own cocotb (e.g. OSS CAD Suite's) instead of the uv environment |

With OSS CAD Suite's Icarus on `PATH`, its bundled cocotb is used automatically:
the suite's simulators set `PYTHONHOME` to its own Python, so only that cocotb can load.

The old lane/PX8 compiler backend has been removed. Test plans are derived
from source declarations independently of target code generation; the window
fabric backend handles placement, routing, and configuration. The old backend
remains available in Git history (e.g. commit 793db53).

## Protocol families

A `param` is a constant with a domain: the program stands for one protocol
per choice of values (docs/PROGRAMMING_MODEL.md, section 3, item 2).

```
param BIT = 64 cycles in [16 cycles, 32 cycles, 64 cycles, 128 cycles]
param BITS = 8 in 7..=8
shifter sender { frame: [0, data(BITS), 1], ... }
```

- A plain `check`/`build`/`run` uses every default.
- `--set NAME=VALUE` (repeatable) picks one member: `spatial run --test
  --set BIT=32cycles --set BITS=7 examples/uart_family.spt`. A value outside
  the domain is refused, and so is a default outside it.
- `spatial family [FILE] [--test] [--json OUT]` compiles every member
  (`--jobs` at a time; tests run one member at a time) and prints one line
  per member: `pass`, or the class of its failure: `language` (the frontend
  refused it), `hardware`/`resources` (proven by counting), `routing`
  (heuristic search), `compiler`/`rules` (not lowered or refused), `tests`
  (compiled, a test failed). `--max` (default 256) bounds the family.

A member is the program with each `param` rewritten to `const`
(`target/members/<stem>.<choice>/`), so every later stage sees an ordinary
program. Ranges take whole numbers or whole cycles; list other values.

## Repository layout

- `src/`: Rust parser, elaboration, source IR, test plans and CLI. The source
  elaborator still includes legacy hardware-dependent checks; it is not yet a
  hardware-independent frontend.
- `backend/lowering/`: source-model lowering and logic packing. The active
  backend remains Python during the CIRCT migration.
- `backend/hardware/`: shared hardware contracts, named targets and routing
  resources, used by both the compiler and the studies.
- `backend/mapping/` and `backend/build.py`: place/route, configuration
  emission, checking and source-to-target orchestration.
- `backend/circt/`: the C++/CIRCT dialect and verification operations.
- `experiments/arch_study/`, `switch_study/`, `heldout/`: architecture studies and
  protocol coverage; these reuse the compiler and hardware models.
- `experiments/legacy_circt/`: historical MLIR/CIRCT and pre-mesh experiments, not the
  active backend; its old hardware targets are not part of window-ASIC CI.
- `sim/`: simulation harness and peers; `examples/`: source programs and
  tests; `editors/`: editor highlighting.

See [the compiler and study interfaces](backend/README.md) and the
[programming-model roadmap](docs/PROGRAMMING_MODEL.md), and
[compiler stages and migration](docs/COMPILER_ARCHITECTURE.md).

## Examples

- [UART](examples/uart.spt), [SPI](examples/spi.spt),
  [I²C target](examples/fabric/i2c_target.spt),
  [USB device](examples/usb_device.spt), and
  [Ethernet](examples/ethernet_tx_coded.spt).
- [UART family](examples/uart_family.spt) and
  [SPI family](examples/spi_family.spt) enumerate parameter choices.
- Editor highlighting is in [editors/](editors/README.md).

Older descriptions of the removed PX8 backend and its configuration contexts
are available in Git history; they do not describe the current chip.

The Rust migration has begun with overlapping-switch geometry
(`spatial model-overlap CONTRACT.json`). The default compiler still calls
Python for lowering, placement, routing and configuration generation. See
[backend/README.md](backend/README.md) for the boundary and verification plan.
