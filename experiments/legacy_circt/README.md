# CIRCT lab: experiments

These files are an archive. Scripts that call `model-ir` or `model-protocol`
require a historical compiler checkout; those commands and the old Rust IR
were removed from the current compiler. Use `backend/` for the window ASIC.

These are historical and exploratory experiments (`backend/`, one level
up); they target older RTL and are not part of the window-ASIC CI. They cover the MLIR dialect and mapper, the grid and lane prototypes,
temporal and coded-stream images, and workload investigations. None of them
is the compiler `spatial` runs. The default flow is `backend/fabric_*.py`
(see the top-level README, "Backends"). Each experiment states what it
verifies; `test.sh` runs them, and the default compiler's own tests, against
the RTL it names.

## Existing frontend and registered dialect

`spatial frontend-mlir FILE.spt` invokes the existing Rust parser and logical
program extraction, without allocating the old hardware. It produces a
`spatial.frontend_program` containing ordered `spatial.frontend_item` operations
for the original logical declarations and `spatial.frontend_input` and
`spatial.frontend_stream` operations for the frontend's connection graph. Each retains the
frontend's JSON data, including available source spans, expressions, checks and
context information. The enclosing operation preserves clock, protocol machines,
the frontend's stated limitations and connection-graph limitations. A test
round-trips the UART program and connection graph through MLIR and checks
equality. This reuses the frontend; it does not
invent a second `.spt` parser.

For each explicit source protocol state machine the exporter additionally emits
a typed, registered `spatial.protocol` operation. Its verifier checks inputs,
state and transition bounds, duplicate rows, actions, and consistency with the
original frontend protocol. `--control-rows` lowers one selected protocol into
the prototype's 16-row, four-state/two-input control table. It removes
unreachable states and merges equivalent synchronous Mealy states, preserving
the source's implicit hold/no-action rows. The report includes the state map
and explicitly marks input binding and full-program compilation as unverified.
An actual `.spt` example, `examples/control.spt`, is lowered this way and its
generated table is exercised on the RTL control tile. This is a component
lowering, not routing the source program or compiling a complete protocol.

`--compile-control` goes further for a narrow complete program: one clock,
one explicit protocol, one or two input pins, and output pins driven by
registers capturing distinct protocol actions. It validates every declaration
and connection before emitting the control table and pad-enable mask. Pin
bindings are reported in JSON. The separate `control_fabric` RTL implements
this exact target, with synchronized inputs and registered outputs; it is not
the existing chip or a general heterogeneous fabric. Other source constructs
are rejected. `examples/control_full.spt` is an end-to-end example.

`--derive-spi-component FRONTEND TIMER SHIFTER PAYLOAD` extracts one specific
source pattern: an idle-low timer driven by shifter busy until done, an
MSB-first data-only frame, falling-edge shifts and rising-edge pin sampling.
It resolves a literal cycle period or one named cycle constant, and emits a
`spatial.spi` workload for the existing SPI prototype mapper. The source's
transaction functions, start expression, output pin binding, other resources,
streams, and tests are not lowered. The supplied payload and hand-written
control FSM are experiment inputs. This is a component experiment, not a
complete compilation of `examples/spi.spt`. Unsupported widths, periods,
frame formats, and clocking relationships are rejected.

`--compile-memory-spi FRONTEND PAYLOAD OUTPUT` targets the integrated
`memory_spi_fabric` experiment. It accepts the strict, explicitly declared
control/datapath pattern in `examples/memory_spi.spt`: its control table comes
from the source `spatial.protocol`, and the timer, shifter, CS, and signal
routes are checked against the implemented ABI. The first 18 words configure
the fabric; the nineteenth is a left-aligned example payload. The test places
that payload in SRAM through the host port. Changing the source protocol rows
changes the control configuration. The compiler rejects unsupported source
items and mismatched pin or control bindings before creating an image.

This is a source-derived control/datapath component, **not a complete `.spt`
transaction compiler**: SRAM preload, bank/address allocation, trigger staging,
and byte transfers still use a hand-written hardware adapter and test driver.
Functions, general streams, arbitrary topology, and cycle-accurate source
timing are not lowered. The source `trigger` is staged until the adapter has
prefetched the word. The result reports `full_program_compiled: false`.
In particular, the legacy backend rejects host-exchanged words wider than
eight bits; its `bytes via bits` calling convention is not evidence for how
12-bit words should be packed. The next compiler step is an explicit typed
word/stream representation and a specified host-to-SRAM packing contract,
before claiming a general source transaction function has been compiled.

`../backend/dialect.cpp` registers these operations, `spatial.fabric`, `spatial.spi`,
`spatial.config_write`, and `spatial.payload` as a real loadable MLIR dialect.
Their verifiers check structural invariants such as operation shape, integer
and result types, duplicate selectors, malformed JSON, and inconsistent
frontend item/connection envelopes. In particular the frontend verifier
preserves `valid`, `invalid`, and `unknown` input-check statuses; it **does not**
turn unresolved/invalid input into a semantically valid program. Many frontend
fields are still encoded in JSON attributes, not typed operations. Full semantic
checking and source-to-protocol lowering remain to be implemented.

`circt-opt --load-dialect-plugin=...` verifies these operations without
`--allow-unregistered-dialect`. The C++ mapper registers the same plugin. The
registered CIRCT `fsm.machine` in `control_fsm.mlir` is parsed and verified by
CIRCT and consumed by the current narrow SPI mapping. The FSM represents state
transitions; the mapper still supplies SPI-specific registered actions, so
this is not a general Mealy-machine lowering.

## Flexible candidate analysis and exact RTL emission

### Current-grid architecture contract

The hardware repository owns `architecture/grid_5x3.json`. It records the
current fabric, including ports, coordinates, switch encodings, configuration
words, memory, and the fixed scheduler. The grid image checker reads its switch
and sink descriptions rather than duplicating their encoding. The hardware
`make grid-contract-check` independently checks elaborated neighbors and tile
instances, and proves the switch's selector logic against the contract.

```sh
python3 experiments/legacy_circt/grid_contract.py summary
python3 experiments/legacy_circt/grid_contract.py target > /tmp/grid-target.mlir
circt-opt --load-dialect-plugin="$SPATIAL_DIALECT" /tmp/grid-target.mlir -o /dev/null
/tmp/spatial-circt-map --map-graph /tmp/grid-target.mlir \
  experiments/legacy_circt/examples/grid_contract_loopback.mlir > /tmp/grid-report.json
python3 experiments/legacy_circt/show_graph.py /tmp/grid-report.json
```

Set `RTL_ROOT` for the image checker or `--contract` for the target exporter
when the hardware checkout is not the default sibling. The generated target is
an **overapproximation** of bit connectivity: it does not encode individual
tracks, turn restrictions, selector conflicts, word streams, or the actual
temporal scheduler. The exact SPI/UART image checker validates concrete routes
against the contract; graph-mapper success alone is not a legal image or a
protocol-fit proof. Memory resources report capacity and touched addresses;
these are not allocated buffers or verified lifetimes. Schedule durations are
abstract, not measured chip timing.

### Typed program and resource graphs

`--memory-spi-graph FRONTEND` first validates the same restricted source used
by `--compile-memory-spi`, then emits a registered `spatial.workload_graph`.
Its ports have explicit MLIR integer types. The 12-bit example includes the
source-derived control table and timer period, two i8 reads, explicit
big-endian low-bit packing to i12, control and timer events, separate rise and
fall signals, a 12-bit shift, unpacking, two i8 writes, feedback, and I/O.
The host's source/destination addresses (100/101 and 200/201) and the memory
adapter milestones come from the RTL test, not from `.spt`; the graph records
that provenance. This is not frontend lowering for general transactions.

```text
trigger ─┬─> read[100] ─order─> read[101] ─┐
         │        └──────── i8 ─────────────┼─> pack i12 ─┬─> shift i12 ─> unpack ─> write[200] ─order─> write[201]
         └──────────────────────────────────┴─> control ──┤      │
                                             timer ◄──────┴──────┤ busy
                                               └──── rise/fall ──┘
```

The graph also contains MISO, MOSI, SCK and the inverted-busy CS path. Its
feedback edges describe connections; they are not one-shot dependencies.

`spatial.target_graph` separately describes tiles, supported operation names,
widths, optional memory depths, single-port occupancy/latency, and directed
links. `--map-graph TARGET WORKLOAD` performs bounded first-feasible placement,
checks typed edge widths, tile capabilities, memory addresses and groups,
routes each dependency through explicit directed links and route tiles, and
builds a simple dependency/resource schedule. A provisional nominal pad
frequency check is performed only when both graphs supply the relevant values.
The graph operations have registered MLIR verifiers and work with `circt-opt`.

The result is **model-only**: it does not emit configuration and does not
prove the topology matches RTL. The test target is an abstraction of the
current slice, not a fully verified chip description. Each operation in the
source example uses a one-cycle abstract duration, including the multi-cycle
shifter, so its reported makespan is *not* transaction latency. Feedback is
routed but not scheduled; selector conflicts, concurrent link bandwidth,
value lifetime/storage allocation, memory arbitration against host traffic,
physical timing, and deadlines are
not yet modeled. The scheduler checks port conflicts for requests actually
present in the workload; an independent two-request fixture tests same-bank
serialization versus two-bank concurrency. It is a first-feasible mapper,
not a hill-climbing optimizer or evidence of full program fit.

For example:

```sh
./target/debug/spatial frontend-mlir experiments/legacy_circt/examples/memory_spi.spt > /tmp/source.mlir
/tmp/spatial-circt-map --memory-spi-graph /tmp/source.mlir > /tmp/workload.mlir
/tmp/spatial-circt-map --map-graph experiments/legacy_circt/candidates/memory-spi-graph.mlir /tmp/workload.mlir
```

The existing Rust `spatial check` / `spatial build` hardware map is retained
for the older target. For this graph mapper, save its JSON output and run
`python3 experiments/legacy_circt/show_graph.py report.json` (or pipe JSON to the script).
It shows every modeled tile, including unused tiles, assigned operations, and
the chosen routes. These are model assignments, not measured utilization;
multiple operations on a tile need not be active concurrently.

The graph tests compare the source-derived control rows and packing with the
RTL-tested image; the standalone RTL-only test also checks the adapter's
read-100, read-101, write-200, write-201 request sequence. They check alternative bank placement and multihop routes,
exercise resource latency versus initiation interval, and reject unsupported
widths, operations, addresses, links, pad estimates and mismatched port types.
Sixty seeded small placement cases are checked against an independent
exhaustive feasibility oracle. This cross-checks the graph's inputs against the working experiment; it is not
a cycle-by-cycle proof of the abstract schedule against RTL.

`spatial-circt-map --analyze ARCH.mlir PROGRAM.mlir` considers the supplied
selector topology, capacities and workload connections without assuming the
prototype's selector order. A selector may take a source or an explicit
`route.<sink>` relay. A bounded backtracking search assigns selectors across all
requested connections and reports the chosen routes and selector-hop cycles.
It can explore changed source ordering, extra relay junctions and changed width
or storage capacities. The `candidates/backtrack*` fixture requires rerouting an
earlier demand to let another use a shared selector.

The same analysis accepts a `spatial.frontend_program` exported by the Rust
frontend. It currently handles only base-context Boolean inputs that are a
simple name or field with one resolved reference. It rejects compound logic,
constants, contexts and unresolved references rather than silently discarding
their semantics. Its candidate route names refer to **logical names**, not
placed physical tile ports. `candidates/loopback-boolean.mlir` routes ten
Boolean dependencies extracted from `examples/loopback.spt`, including one
two-hop route. The report explicitly counts two unmodeled word streams; it is
not a statement that the full program fits.

This model is intentionally limited: the hand-authored SPI mode assumes one
shifter and one store; frontend mode does not check resource fit. Both use
Boolean selector routes with a uniform per-hop cycle cost and assume unlimited
fanout. Neither places tiles or models shared-link traffic capacity, word-wide
links, memory-port arbitration, concurrency, protocol correctness, physical
wire delay, or input-to-output deadlines. It explores at most 64 routes and
100,000 search steps; reaching the limit reports unknown feasibility. Reports
explicitly state that RTL fidelity is unverified and no image was emitted.

The separate image-emission mode targets exactly the **implemented prototype
ABI**. It requires the actual RTL's ordered selector wiring, 16-bit shift
width, four-word register file, and four-state/two-input control capacity. It
rejects incompatible hypothetical changes instead of emitting a misleading
bitstream. `prototype.mlir`, `spi.mlir`, and `control_fsm.mlir` describe the
initial narrow SPI case. The mapper emits 18 configuration words and a TX
payload, plus inspectable registered MLIR configuration operations. The
hardware repository's `circt_image_tb.v` loads those words at the configuration
and payload ports and checks pin behavior. The mapper does not generate RTL.

The user-provided pad assumptions are provisional estimates: approximately
66 MHz maximum output frequency and 10 ns round trip through pads and mux,
not measured CMOS5L silicon results. The mapper checks a nominal output
frequency against the estimate; it does not use 10 ns as proof of any
input-to-output timing guarantee.

## Build and run

Install a compatible CIRCT distribution with C++ headers and shared libraries.
The local experiment used official `firtool-1.164.0`; the downloaded archive's
checksum matched the release checksum. This machine needed a newer glibc loader
and a Z3 compatibility library path, which are system-specific.

```sh
cargo build --locked --bin spatial
CIRCT_PREFIX=/path/to/circt OUT=/tmp/spatial-circt-map experiments/legacy_circt/build.sh
SPATIAL_DIALECT=/tmp/libSpatialDialect.so
./target/debug/spatial frontend-mlir examples/spi.spt > /tmp/frontend.mlir
/path/to/circt-opt --load-dialect-plugin="$SPATIAL_DIALECT" /tmp/frontend.mlir -o /dev/null
/tmp/spatial-circt-map --analyze experiments/legacy_circt/prototype.mlir experiments/legacy_circt/spi.mlir
./target/debug/spatial frontend-mlir examples/loopback.spt > /tmp/loopback.mlir
/tmp/spatial-circt-map --analyze experiments/legacy_circt/candidates/loopback-boolean.mlir /tmp/loopback.mlir
./target/debug/spatial frontend-mlir experiments/legacy_circt/examples/control.spt > /tmp/control.mlir
/tmp/spatial-circt-map --control-rows /tmp/control.mlir handshake /tmp/control.mem
make -C ../protocol-emulator tile-control-image-test IMAGE=/tmp/control.mem
./target/debug/spatial frontend-mlir examples/spi.spt > /tmp/source-spi.mlir
/tmp/spatial-circt-map --derive-spi-component /tmp/source-spi.mlir sck_clock bits 165 > /tmp/source-component.mlir
/tmp/spatial-circt-map experiments/legacy_circt/prototype.mlir /tmp/source-component.mlir \
  experiments/legacy_circt/control_fsm.mlir /tmp/source-component.mem > /tmp/source-mapped.mlir
make -C ../protocol-emulator tile-circt-image-test IMAGE=/tmp/source-component.mem
./target/debug/spatial frontend-mlir experiments/legacy_circt/examples/memory_spi.spt > /tmp/memory-spi.mlir
/tmp/spatial-circt-map --compile-memory-spi /tmp/memory-spi.mlir 2652 /tmp/memory-spi.mem
make -C ../protocol-emulator tile-memory-spi-image-test IMAGE=/tmp/memory-spi.mem
./target/debug/spatial frontend-mlir experiments/legacy_circt/examples/control_full.spt > /tmp/control-full.mlir
/tmp/spatial-circt-map --compile-control /tmp/control-full.mlir /tmp/control-full.mem
make -C ../protocol-emulator control-fabric-image-test IMAGE=/tmp/control-full.mem
/tmp/spatial-circt-map experiments/legacy_circt/prototype.mlir experiments/legacy_circt/spi.mlir \
  experiments/legacy_circt/control_fsm.mlir /tmp/spi.mem > /tmp/mapped.mlir
make -C ../protocol-emulator tile-circt-image-test IMAGE=/tmp/spi.mem
```

Run the regression with executable paths for the mapper, CIRCT tool and plugin:

```sh
CIRCT_MAP=/tmp/spatial-circt-map CIRCT_OPT=/path/to/circt-opt \
SPATIAL_DIALECT=/tmp/libSpatialDialect.so experiments/legacy_circt/test.sh
```

Set `SPI_IMAGE_TB` to the absolute path of
`../protocol-emulator/build/verilator/tile_circt_image/Vcirct_image_tb` to run
all generated 1-, 5-, 8-, 12- and 16-bit images through the RTL pin peer. If it
is absent, the script reports RTL as skipped. Likewise `CONTROL_IMAGE_TB`
selects the executable built by `tile-control-image-test`; without it the
source-to-control RTL case is reported as skipped. The tests also verify real Rust
frontend exports, malformed registered operations, alternate topologies,
selector conflicts, unsupported image targets, and the registered CIRCT FSM.
They compare 30 seeded small selector graphs against exhaustive search,
including satisfiable and conflicting cases. This validates the solver on
those graphs, not the physical fidelity of the model. Forty seeded source
control graphs are also compared against the existing Rust logical-state
reference, including every reachable table row and equivalence class.
This is not a regression of the full existing chip.
Set `FULL_CONTROL_IMAGE_TB` to the executable built by
`control-fabric-image-test` to exercise the complete restricted program.
For the memory-backed source component, set `MEMORY_SPI_IMAGE_TB` to the
executable built by `tile-memory-spi-image-test` and `MEMORY_SPI_FIXTURE` to
the hardware repository's `test/data/spi12.mem`. The regression checks that
the freshly compiled image matches the fixture, runs it through the SRAM-backed
fabric and signal routes, and verifies a source-control mutation prevents the
reference transfer.

## Corpus coverage

The hardware repository also contains a standalone `fabric_v2_memory`
experiment with two timers, two shifters, configurable Boolean selectors,
two SRAM banks and a finite memory adapter. The following two restricted
commands emit 26 configuration words for that experiment:

```sh
spatial frontend-mlir experiments/legacy_circt/examples/memory_spi.spt > /tmp/spi.mlir
spatial frontend-mlir examples/uart.spt > /tmp/uart.mlir
spatial-circt-map --compile-v2-spi /tmp/spi.mlir /tmp/v2-spi.mem
spatial-circt-map --compile-v2-uart /tmp/uart.mlir /tmp/v2-uart.mem
spatial-circt-map --compile-v2-uart-stream /tmp/uart.mlir /tmp/v2-uart-stream.mem
spatial-circt-map --compile-v2-unified-spi /tmp/spi.mlir /tmp/v2-unified-spi.mem
spatial-circt-map --compile-v2-unified-uart /tmp/uart.mlir /tmp/v2-unified-uart.mem
```

The SPI compiler validates the restricted source and exact supported control
table; the UART compiler validates the restricted 8N1 source. Both preserve
the supported source timing and widths in the image, but use fixed placement,
routes and SRAM packing. Reports explicitly mark `general_mapping` and
`full_source_program_compiled` false. In particular, the hand-written finite
SRAM adapters replace general transaction/stream lowering, the finite-wrapper
UART receiver is not autonomous, and source-to-pin timing is not proved. The
separate streaming wrapper supports independent UART RX with bounded queues and
host-supplied SRAM regions. The unified target produces 27-word images with
an explicit SPI/UART mode; it uses the same tiles and SRAM for both modes.
Host-provided TX length and RX capacity are outside the image. Unsupported
changes are rejected rather than silently encoded. They are not production
configuration images or evidence of broad protocol fit.

`experiments/legacy_circt/test.sh` tests both emitters and rejects unsupported source changes.
Set `V2_MEMORY_IMAGE_TB` to the hardware repository's built
`build/verilator/fabric_v2_memory/Vmemory_fabric_tb` to run the actual
compiler-produced images against the same reconfigurable RTL and functional
SRAM models. Set `V2_UART_STREAM_IMAGE_TB` to
`build/verilator/fabric_v2_uart_stream/Vuart_stream_tb` to run the generated
UART stream image, including receive-only and same-bank contention tests.
Set `V2_UNIFIED_IMAGE_TB` and both `V2_UNIFIED_*_FIXTURE` paths to check
both unified images and run the same-fabric RTL test. The hardware repository
also has a black-box chip-pin test using these checked-in fixtures; gate-level
and physical CI for the unified top are not yet established.
These standalone RTL-only tests do not replace gate-level tests.

Run `python3 experiments/legacy_circt/corpus.py --help` for the required tool paths and JSON
output options. It exports and verifies every `.spt` in the selected directory,
then tries the restricted typed-workload lowering and graph mapping, each explicit protocol graph on the control tile and independently
checks emitted tables against source semantics. It probes each declared
timer/shifter pair against the restricted SPI component pattern. It also attempts complete
mapping to the restricted control fabric, recording per-program rejection reasons.
`--require-full` exits nonzero until every full program has a real mapping.

The current 35-example WIP corpus yielded 35 frontend exports and dialect
verifications. Five programs declare explicit protocol graphs: two component
tables were emitted and checked, and three minimized graphs exceeded four
states. **Zero complete programs were mapped.** Most examples describe their
protocol through timers, shifters, functions and streams rather than explicit
protocol graphs; they need semantic lowering before the new architecture's
coverage or topology can be evaluated. The typed-graph probe reports lowering
unsupported separately from mapping failure and abstract placement; none means
whole-program fit or hardware equivalence. These numbers are a pipeline coverage
snapshot, not a finding that the candidate fabric fits or fails the protocols.
The corpus now also probes an experimental UART 8N1 structural lowering.
It builds a typed graph with separate TX and RX, frame operations, the RX
falling-edge detector, host streams and source-derived first-tick timing.
This narrow prototype runs in the CIRCT-side tool over verified frontend MLIR
and emits registered MLIR; it is not yet a general CIRCT conversion pass.
It marks the graph `analysis_only`, and image mapping refuses it:
operation behavior, timing, host transport, selectors and RTL implementation
have not been established. For example:

```sh
target/debug/spatial frontend-mlir examples/uart.spt > /tmp/uart.mlir
/tmp/spatial-circt-map --uart-graph /tmp/uart.mlir > /tmp/uart-graph.mlir
/tmp/spatial-circt-map --verify /tmp/uart-graph.mlir
/tmp/spatial-circt-map --assess-graph experiments/legacy_circt/candidates/memory-spi-graph.mlir /tmp/uart-graph.mlir
/tmp/spatial-circt-map --assess-graph experiments/legacy_circt/candidates/uart-capability-hypothesis.mlir /tmp/uart-graph.mlir
```

The explicit assessment mode reports capability and exclusive-resource
deficits or an abstract placement without claiming hardware fit or timing.
The corpus includes both assessments for UART. For operation assumptions,
RTL inventory, target scope and exact limitations see
[UART architecture assessment](UART_ARCHITECTURE_ASSESSMENT.md).

The current baseline corpus yields one `structural_graph_only` (UART) and 34
`lowering_unsupported` results. In `experiments/legacy_circt/examples`, the restricted
`memory_spi.spt` graph receives an abstract placement, while two control
examples cannot yet use that lowering. This is a compiler coverage result,
not a protocol-support verdict. The baseline USB example is a low-speed
packet transmitter and the Ethernet examples are 10BASE-T transmitters;
their presence is not evidence of full USB or Ethernet support.
For source-derived I2C/JTAG connections, hypothetical selector conflicts,
route-cycle probes, and an explicit memory contention comparison, see
[the follow-up investigations](investigations/README.md). These do not lower
complete I2C/JTAG programs or constitute mapped/physical results.
The restricted timer/shifter pattern matched one of 80 pairs probed across the
corpus: the timer and shifter in `spi.spt`. That count measures this extractor's
coverage, not how many protocols the hardware could support.

The next compiler milestone is to lower more checked frontend operations into
typed operations, then place and route those operations onto
explicit heterogeneous tiles. Keep exact-target image emission separate from
hypothetical candidate analysis until each candidate has corresponding RTL and
calibration. The upstream [CIRCT FSM dialect](https://circt.llvm.org/docs/Dialects/FSM/)
and [MLIR dialect conversion framework](https://mlir.llvm.org/docs/DialectConversion/)
provide relevant infrastructure; they do not by themselves prove a protocol
mapping or replace the target-specific verifier.

## Structured grid experiment

`--compile-grid-spi FRONTEND OUTPUT` and `--compile-grid-uart FRONTEND OUTPUT`
validate the restricted existing SPI and UART components and emit 66-word
images for the hardware repository's `experiments/grid_fabric` grid. The
mapper allocates four finite tracks per directed link and backtracks on signal
conflicts, with fixed tile placement and two loop-free dimension-order turn classes. Its
JSON report records assigned tracks and the required host words. SPI and UART
run on the same actual grid RTL and two SRAM macro models; the test covers
concurrent UART TX/RX and reconfiguration.

This is still a restricted compiler experiment. Tile placement and frame
scheduling are fixed, the word-wide SRAM path is dedicated, and full
source control/stream lowering and physical timing are not proven. A failure
of this turn-restricted router does not prove the topology cannot support a
workload through some other placement or routing algorithm. Set
`GRID_IMAGE_TB`, `GRID_SPI_FIXTURE` and `GRID_UART_FIXTURE` when running
`experiments/legacy_circt/test.sh` to regenerate and execute both images against the grid RTL.

`grid_crc_profile.py --frontend PATH --mapper PATH PROGRAM...` extracts CRC
width, polynomial, check residue and initialization from verified source
frontend IR into the grid CRC tile's partial register profile. Its output
explicitly reports that connections and the protocol are not lowered. The
hardware pin regression uses profiles extracted from `usb.spt` and
`ethernet_tx.spt`, with the earlier USB and Ethernet test payloads. This checks
CRC capability only; it is not a packet compiler or a timing proof.

`grid_jtag_component.py` checks the existing JTAG source's pin bindings, timer,
shifter connections and `scan8` body, then adapts the matching grid SPI base
image to a fixed dual-lane eight-bit component. The host supplies adjacent TDI
and TMS bytes in SRAM and reads TDO back. The hardware pin test uses this image.
The report marks the full source function, dynamic `step`, TAP sequencing and
exact cycle equivalence as uncompiled or unverified; it is not a general JTAG
mapper.

`investigations/stream_credit_bound.py` computes the conservative FIFO bound
from explicit refill latency, byte period, startup burst and fair-service
assumptions. It reports an overloaded bank separately and makes no claim of
physical timing or general deadlock freedom. The hardware experiment tests
depth two with three contending bank clients and a delayed ordered return.

## JTAG and coded packet experiments

`compile_jtag_test.sh SOURCE TEST_NAME PREFIX CIRCT_MAP GRID_SPI_IMAGE` lowers
literal `step`/`scan8` calls from a source test to an SRAM stream and a
programmable-sequencer image. It rejects unsupported statements, and only pads
partial bytes when the TAP is known to be idle. Peer assertions are reported as
simulation checks, not synthesized read operations.

`compile_coded_stream.sh SOURCE usb|ethernet PAYLOAD_HEX PREFIX CIRCT_MAP`
lower source-checked USB DATA0 or the Ethernet stored-frame fragment to the
grid's coded stream resource. Ethernet uses the source `WIRE_FRAME` and takes
an empty payload argument. The output includes `.program.json` with SRAM
payload bytes, `.mem` with chip configuration, `.routes.json` with CIRCT bit
routes, and `.map.txt` with an ASCII grid and its routed resources. The map
is a configuration view, not physical utilization or a complete schedule.

The USB path covers low-speed DATA0 transmit only. The Ethernet fragment does
not compile the source's link-pulse session or implement an analog PHY. These
are exact semantic profiles and do not imply general source-program support.
Run `test_jtag_trace.sh CIRCT_MAP` and `test_coded_stream.sh CIRCT_MAP` to
regenerate the chip fixtures and exercise source mutations and rejection.

`compile_temporal_function.sh SOURCE FUNCTION EXAMPLE_HEX PREFIX CIRCT_MAP`
(`--lower-temporal-function`) compiles a whole exported function onto the 5x3
grid's sequencer: `spi.transfer` (`examples/spi.spt`, 8 rows; the source's
`selected` and `cs_n` registers become registered LUT4 cells, its three timers
timers 0-2) and `i2c.write_read` (`examples/i2c.spt`, 16 rows; START, repeated
START and STOP follow the source's `condition()` patterns, each `write()`/
`read()` is an SRAM frame, and a per-frame tag in shifter 1, latched by a LUT4
cell, marks the frame before `restart()`). Declarations must match
`profiles/spi_transfer.json` or `profiles/i2c_write_read.json` (`HALF` is a
parameter); bodies are compiled statement by statement and anything outside
the subset is rejected. Besides the image and routes, the program record has an
`interface` (source pin to chip pin, and how call arguments become SRAM bytes
and host words, in a small expression language), and `.plan.json` holds the
source's tests and invariants from `spatial test-plan FILE`. The grid UART
backend (`--compile-grid-uart`) reports the same `interface` for its streams.
The hardware repo's generic runner, `test/cocotb_tests/test_compiled.py`, takes
these three files and replays the source's own tests at the chip pins with the
`sim/peers` devices. `test_temporal_functions.sh CIRCT_MAP` compares them with
the hardware fixtures and checks parameters and rejection.

Sequencer programs may exceed the hardware's 16-row page. Lowerings emit the
flat `program` (rows with absolute successors) and the `stretchable_rows` whose
entry may be delayed while their own action is held. `grid_pager.py`, called by
`grid_coded_image.py`, splits a longer program into up to 16 contiguous SRAM
pages with the fewest pages: edges leaving a page must target a stretchable row
(through a local page row, which costs about 45 clocks at run time) or a halt
row (copied into the page). Pages sit at the top of the host bank; the image
sets word 94 and the program record gains `interface.setup_sram`, which the
runner writes after arming. Programs that fit one page are unchanged.
`i2c.write_read` marks its START hold, inter-frame, STOP and restart rows
(SCL is low or a START is held, so a controller may stretch them); SPI and the
Ethernet session mark none yet. `PAGE_ROWS=12` forces `write_read` onto two
pages for the `i2c-write-read-paged` fixture. `test_grid_pager.py` checks
that paged programs make the same row-by-row actions as the flat program.

`compile_coded_stream.sh SOURCE ethernet_session '' PREFIX CIRCT_MAP` compiles
the whole exported `transmit()` of `examples/ethernet_tx_coded.spt` onto the
5x3 grid. Declarations must match `profiles/ethernet_session.json` exactly
(`NLP_TICK` and the frame bytes are parameters); the session body is compiled
per statement: `repeat N { wait next cadence.tick }` uses shifter 0 as an
N-tick counter, `fire link_pulse` starts timer 2, `wait pulse.fall`/`wait
tail.tick` wait on the sequencer's routed event inputs and `bits.send` starts
the half-bit timer that releases the armed frame. The pin contexts become the
output functions of registered LUT4 cells; that is exact only because the
body compiler rejects pulses while `sending` is set, unequal repeat counts and
a frame without its tail wait. `generate_ethernet_session.py` rewrites
`NLP_TICK` for the fast gate-level fixture.
