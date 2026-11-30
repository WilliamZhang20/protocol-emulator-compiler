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
| `spatial --legacy run` | Build for the legacy chip, then type test statements at the program in simulation |

Commands find the nearest `main.spt`, or take a file: `spatial run --test examples/spi.spt`.

## Backends

**The default backend is the CIRCT fabric flow** (`circt/`): it lowers the
program to actors on the actor chip, places and routes it on the chip's
switches, checks the configuration with an independent decoder, and runs the
tests at the chip's pins. Its target is `mesh_3x5_A3H` (a 3 x 5 grid of
timers, shifters, logic cells, a CRC and I/O cells, one switch per 2 x 2 group
of cells, every cell populated, control actors with registered outputs), the
chip that passed GDS, gate-level tests and precheck (RTL `2634bc4`, CI run
46367538911). The runner pins protocol-emulator `3bfb547` on
`experiment/blank-fill`: that chip, its reference peers, and the committed
images this compiler produces (`src/fabric.rs`, `RTL_REVISION`). Registered
actors cost one clock per actor stage; the lowering delays the other inputs
of each consumer to match (`circt/fabric_lower.py`,
`balance_registered_actors`).

- `spatial check` compiles and prints the placement, one line per cell.
- `spatial build` writes `target/main.mesh_3x5_A3H.{hex,plan.json,mesh.json}`:
  the configuration vector, the tests and the interface.
- `spatial run --test` builds, then runs every `test` at the mesh pins in the
  RTL's own runner (`test/Makefile.mesh`), against the RTL's reference peers.

A refusal names its class: `hardware` (proven by counting resources),
`compiler` (not lowered yet), or `routing` (no routing found; heuristic).

Running tests needs Python 3.10+, [uv](https://docs.astral.sh/uv/) (the
locked cocotb environment), git, make, and Icarus Verilog or Verilator. The
first run fetches the RTL into `~/.cache/spatial`. Options:

| Variable | Effect |
| --- | --- |
| `SPATIAL_RTL_DIR=/path/to/protocol-emulator` | Use a local RTL checkout. It must contain `test/Makefile.mesh` |
| `SPATIAL_SIM=icarus` or `verilator` | Choose the simulator. Icarus is the default when installed |
| `SPATIAL_COCOTB_CONFIG=/path/to/cocotb-config` | Use your own cocotb (e.g. OSS CAD Suite's) instead of the uv environment |

With OSS CAD Suite's Icarus on `PATH`, its bundled cocotb is used automatically:
the suite's simulators set `PYTHONHOME` to its own Python, so only that cocotb can load.

The interactive console (`spatial run` without `--test`) and `--physical-map`
belong to the legacy backend.

### The legacy backend (`--legacy`)

`spatial --legacy check|build|run` uses the original compiler for the 8x4
lane chip (`HARDWARE_REVISION`, writing `target/image.bin`).

`spatial --legacy check` and `spatial --legacy build` show both resource
totals and the physical assignment for each named tile: tile index,
configuration address, and the pulse or level lines it drives. Pin-edge cells
appear under their generated `uioN.rise` or `uioN.fall` names.

To compare configured edges against coordinates extracted from an OpenDB
placement, pass the coordinate JSON to `spatial --legacy check`:

```sh
spatial --legacy check examples/memory_dual_channel.spt \
  --physical-map docs/spatial-placement-vector-output.json
spatial --legacy run --test --physical-map docs/spatial-placement-vector-output.json \
  examples/memory_dual_channel.spt
```

This reports per-edge and aggregate Manhattan distances between placed state
centroids and GPIO terminals. It then searches unique timer-index assignments
for the same workload. Missing physical endpoints are counted and excluded
from the cost. These coordinates are a placement-locality proxy, not routed
wire lengths, timing or PPA results. With `--legacy run --test
--physical-map`, the compiler recompiles the timer-index candidate with the
lowest modelled distance and runs the program's tests against that image.

The legacy simulator needs Verilator 5.036 or newer. Programs mapped to
protocol actors need actor ABI 2, which the pinned legacy revision (ABI 1)
lacks: simulation checks the RTL for the ABI marker and reports a mismatch
before building. `SPATIAL_RTL_DIR` must then contain `test/Makefile`. For
RTL cycle occupancy, set `SPATIAL_PROFILE_RTL=1`. The run report then
includes:

- per-test sequencer event and FIFO wait share;
- shifter-active share and the maximum number of concurrent shifters;
- SRAM-port busy fraction and correlated TX FIFO empty stalls;
- for stored streams, the controller's scheduling interval from an SRAM
  data read to an engine FIFO push (not SRAM macro latency).

The full state occupancy is kept as an `RTL_PROFILE` record in
`target/simulation.log`.

## Repository layout

- `src/`: the frontend (parser, elaboration, test plans, `model-ir`), the
  CLI (`main.rs`, `fabric.rs` for the default backend), and the legacy
  backend.
- `circt/`: the default compiler: `fabric_arch` (contracts),
  `fabric_lower` (actors from the frontend's IR), `fabric_map` (place, route,
  emit, check), `fabric_group` (group switches) and `fabric_build`.
  - its tests: `test_fabric_lower.py`, `test_fabric_map.py`;
  - `heldout/`: the held-out protocol matrix;
  - `switch_study/`: the switch-sharing study.
- `circt/lab/`: experiments (the grid and lane prototypes, the MLIR
  dialect, temporal and coded-stream images) and their own `test.sh`.

## Examples

- [`examples/loopback.spt`](examples/loopback.spt): the starter project.
- [`examples/uart.spt`](examples/uart.spt): full-duplex UART, tested against a terminal.
- [`examples/spi.spt`](examples/spi.spt): an SPI controller with a host-callable `transfer`.
- [`examples/i2c.spt`](examples/i2c.spt): an I2C controller with `write_read`, NACK reporting and clock stretching.
- [`examples/usb.spt`](examples/usb.spt): a low-speed USB packet transmitter: NRZI, bit stuffing, CRC16 and end of packet in the fabric.
- [`examples/protocol_control.spt`](examples/protocol_control.spt): a two-state protocol graph mapped onto a spatial control actor.
- [`examples/protocol_control_controller.spt`](examples/protocol_control_controller.spt): an oversized pulse-driven graph lowered to the PX8 controller and checked over a UART peer.

Protocol actors use a fixed signal line and two-valued transitions:

```text
protocol handshake on request {
    transition 0 low -> 0
    transition 0 high -> 1 action 1
    transition 1 low -> 0 action 2
    transition 1 high -> 1
}
```

The experimental actor ABI 2 has two actors. Each supports either four states
with two selected signal-space lines, or eight states with one selected line,
and three pulse outputs (`handshake.action1` through `.action3`). Before
fitting, the compiler removes unreachable states
and merges behaviorally equivalent states; it reports source and mapped state
counts. A state/input pair can appear once; omitted rows hold their state
without an action. `spatial check` reports actor placement and
action lines. The mapper tries the available actor assignments and favors the
actor beside a shifter when that graph reads the shifter's lines or drives its
`start` signal. The report shows these channel-local signal pairs and the
number of actor assignments evaluated, plus the actor's one-cycle registered
stage. Candidate assignments, concurrent actor count, and locality scores are
shown to make the choice auditable; routed wire length still needs physical
implementation data. The mapper also evaluates a PX8 controller implementation
for one graph when it is driven by a free-running timer tick pulse (P4–P25),
low-input rows hold state, there are at most two actions, and no exported
functions need the controller. The timer's first and repeating intervals must
both exceed the controller's worst transition service time, so sticky pulse
events cannot collapse while the previous transition is executing. When an
actor also fits, the report compares both options; the one-cycle actor remains
selected for its lower latency and parallel execution. If the actor does not
fit, the feasible controller candidate is selected. Controller actions use
the PX8 `FIRE` outputs on P2 and P3; this implementation is serialized by the
controller and does not run in parallel with another controller function. The
report includes its worst-case service cycles per input event, excluding time
waiting for an input, and the verified minimum input interval. Level-triggered
graphs and graphs outside these constraints still fail with a mapping
diagnostic.

The target map includes eight configurable pin-edge cells (shared by rise and
fall requests), two CRC engines, counter hit pulses on lines 24–25, and the
current timer resync/hold register layout. `spatial check` reports edge-cell
usage and rejects programs requiring more than eight distinct pin edges.

The shifter's bit coder can be configured with `stuff_after`, `stuff_ones`,
`nrzi`, `code_received`, `arm_at_zero`, `invert_crc_tail`, `bit_strobe`,
`crc_tail_bits`, `manchester`, `stuff_while` and `crc_skip_bits`. A CRC's
`link: <shifter>` takes its absorb, data and emit signals directly from that
shifter. The [coded Ethernet example](examples/ethernet_tx_coded.spt) uses
Manchester transmit and a linked CRC32 tail; it compiles into 363 bytes and
uses three logic cells and no counters. The original example uses eight cells,
two counters and 433 bytes.
Its full-length RTL tests pass the independent Ethernet peer's frame,
FCS, Manchester, TP_IDL and repeated-session checks at 40 MHz; the accelerated
link-gap tests pass as well.

The language reference is the crate documentation: `cargo doc --open`.

Editor highlighting for VS Code, Vim, Neovim, Emacs, Helix and Zed: [`editors/`](editors/README.md).

- [`examples/jtag.spt`](examples/jtag.spt): JTAG scans against a 16-state TAP, including IDCODE and IR/DR register access.

- [`examples/swd.spt`](examples/swd.spt): raw SWD host transfers, line reset, DP reads/writes, ACK/parity and bus turnaround checks.

- [`examples/ps2.spt`](examples/ps2.spt): PS/2 keyboard reception with odd parity and stop checking; host-to-device commands are outside this example.

## Layout

- `src/`: the compiler and the `spatial` command.
- `sim/`: the simulator harness and built-in peers (simulated devices), embedded into the binary.
- `examples/`: example programs, which are also the end-to-end tests.
- `editors/`: syntax highlighting for `.spt` in common editors.

## State machines and word compares

These describe protocol behaviour; how the compiler implements them is
the target's business (the reorganised fabric uses contexted switches and
the word network's compare, see `circt/fabric_lower.py`). They compile
only for the reorganised fabric: `spatial build` and `spatial check`
refuse them, and `spatial test-plan` and `spatial model-ir` accept them.

```spatial
compare addressed on rx { value: 0x90, mask: 0xFE }

machine bus {
    state IDLE { on start -> ADDRESS }
    state ADDRESS {
        on addressed.match -> SELECTED
        on addressed.mismatch -> IDLE
    }
    state SELECTED {
        on start -> ADDRESS     // a repeated START
        on stop -> IDLE
    }
}
shifter rx { start: if bus.ADDRESS { scl.fall } else { 0 }, ... }
```

`compare NAME on SHIFTER { value, mask }`:
- every word the shifter receives is compared once: `(word & mask) ==
  (value & mask)`. Exactly one of `NAME.match` or `NAME.mismatch` pulses
  for it;
- the pulse comes after the shifter's `word` event for that word and
  before its next `word`. The delay is a property of the target, reported
  by the compiler (`compare_latency` clocks on the reorganised fabric); a
  program whose timing needs a shorter delay must be refused, not
  shortened.

`machine NAME { state S { on EVENT -> T ... } ... }`:
- the first state is the state at reset and whenever the fabric starts;
- the machine is in exactly one state in every clock. An `on` names a
  pulse or a level (any single signal; `NAME2.STATE` of another machine is
  a level). In a clock where the machine is in S, S's `on` lines are
  checked in source order and the first whose signal is high is taken;
  the others are ignored in that clock, not remembered. Signals not named
  by S's `on` lines are ignored while in S. A level keeps acting in every
  clock it is high;
- a transition taken in clock t takes effect at the end of t: `NAME.S`
  is a level that is 1 in exactly the clocks the machine is in S, from
  the clock after entering S to the clock it leaves it (the same timing
  as a `reg`);
- `if NAME.S1 { a } else if NAME.S2 { b } else { c }` selects a signal by
  state: in each clock it is the arm of the machine's current state. It
  may be used wherever a single signal is (tile inputs, pins, `on`
  lines), and its arms may be selections of other machines;
- self-loops and unreachable states are allowed; a state with no `on`
  lines is final;
- a target may bound states per machine and `on` lines per state (the
  reorganised fabric: 4 states, 2 `on` lines each). A machine beyond a
  bound is refused with that limitation; the compiler never merges,
  drops or reorders `on` lines to make it fit.

A receive stream can carry only the words received while a level is high:

```spatial
export stream data: rx -> host { gate { open: bus.SELECTED } }
```

A word passes if the level is high when the shifter's `word` event for it
occurs; otherwise it is dropped.

## Configuration contexts

`contexts(level)` groups both configurations in one place. The flag's
initializer makes the starting selection explicit:

```spatial
flag phase = 0
pin tx: out = sender.out
timer bit { every: 64 cycles, first: 64 cycles, pulse, run: sender.busy until sender.done }
contexts(phase) {
    context 0 {
        shifter sender { frame: [0, data(8), 1], idle: 1, shift: bit.tick }
    }
    context 1 {
        shifter sender { frame: [0, data(8), even, 1], idle: 1, shift: bit.tick }
    }
}
```

Both `context 0` and `context 1` are required, in either order. Context 0 can
declare the physical resources; context 1 configures those same resources
without allocating extra hardware. Declarations outside the block are shared
by both configurations. Flags accept `= 0` or `= 1`; existing declarations
without an initializer continue to start at zero. An external pin selector's
initial value comes from the external signal, not the flag initialization.

The selector may be a pin level, controller flag, or another fabric level. The
hardware changes contexts together, two clocks after the selecting level
changes. State (shifted bits, counters, timers) is shared: switching contexts
does not reset it. Switch framing between transactions unless the protocol is
designed for a mid-transfer change.

Contexts permit overrides of existing **pins, timers, shifters, counters and
logic cells (`reg`s)**. Omitted tile fields inherit the shared declaration (or
context 0 when the resource is declared there). A `reg` override supplies a
new formula; its `init` and `on` settings inherit unless restated. Its output
flop retains its value when the context switches while the fabric is running.
Pin overrides specify the complete mode/source; pad assignments remain shared. CRC and byte
tiles have no hardware context banks. Context-specific runtime writes are not
exposed yet. Runtime `.set`, `.drive`
and `.release` operations update both banks; `.drive()` restores the shared pin
declaration (or its context 0 declaration) in both banks.

See [`examples/contexts.spt`](examples/contexts.spt) for 8N1/8E1 UART framing
and paired pin switching, and [`examples/contexts_initial_one.spt`](examples/contexts_initial_one.spt)
for starting directly in context 1. [`examples/contexts_logic.spt`](examples/contexts_logic.spt)
switches a logic-cell formula while sending UART bytes. The UART test peer accepts optional `parity: "even"`
or `parity: "odd"`; its default remains 8N1. Run:

```sh
cargo test --locked
cargo run -q -- run --test examples/contexts.spt
```

## Setting flags

These are built-in controller operations; they need no `fn` definition:

```spatial
flag sending = 0, receiving = 0

export fn begin_sending() {
    set_flags(sending)             // sending=1, receiving=0
}
export fn enable_both() {
    set_flags(sending, receiving)  // sending=1, receiving=1
}
export fn stop() {
    clear_flags()                 // sending=0, receiving=0
}
```

`set_flags(...)` replaces the complete flag set: listed flags become 1 and
all unlisted flags become 0. It requires at least one flag. `clear_flags()`
takes no arguments and sets every flag to 0. The old `flags(...)` spelling
is rejected with migration guidance. Updating just one flag while preserving
the others is not exposed by this compiler yet.

## Packets and burst transfers

Use `export packets` when boundaries and receive errors matter:

```spatial
export packets send: host -> bits
export packets recv: bits -> host
```

Host-side tests and the interactive console use:

```spatial
send.write_packet([0xA5, 0x3C])
expect recv.read_packet() == packet([0xA5, 0x3C], error: 0)
```

A packet read consumes through the first EOP-tagged byte, returns its data and
an `error` bit (OR of the received byte-error tags), and leaves the next packet
queued. `error: 1` is visible data rather than an automatic test failure. Byte
streams retain their existing automatic parity/stop-error checks. Packet and
byte methods cannot be mixed on a stream. Empty packets are rejected because
there is no byte on which to carry EOP. TX packet writes currently carry EOP,
not host-injected ERR; receive errors come from the hardware.

Shifter settings expose existing RTL register `0x32 + shifter_index`:

- `burst`: subsequent words share one frame's pre/parity/post bits.
- `end: level`: a high level marks the current word as the last. This is
  required in burst mode because the hardware always observes this selector.
  For EOP-tag-only termination, supply a zero-valued `reg`.
- `end_on_packet`: a TX FIFO byte tagged EOP also ends the burst. Requires a
  host-to-shifter FIFO connection. It is required for TX packet streams
  without a byte-processing pipeline.
- `abort: signal`: while asserted, drops the in-flight word without a receive
  push or word-completion event. It returns to the configured idle level; it
  does not disable the pin driver. It can also be used without burst mode.

FIFO starvation also ends a transmit burst in the existing RTL; the new API
cannot make an insufficiently fed frame continuous. The host must keep up.
RX packet exports require burst mode with an end condition, or a byte pipeline
that establishes boundaries with `tag` or `unescape`. EOP tags are local
FIFO metadata, not a packet delimiter magically added to the external wire:
protocol programs must implement their actual on-wire framing.

Abort does not flush queued TX bytes, already received bytes, or their partial
packet prefix. It does not synthesize a final EOP/ERR byte. The abort example
therefore cancels the first word before any receive byte is emitted, with no
further TX data queued, then starts a fresh packet. Recovering a partial packet
that already emitted bytes needs a protocol-specific resynchronization/flush
policy, outside this slice.

Run the examples:

```sh
cargo run -q -- run --test examples/packets.spt
cargo run -q -- run --test examples/packet_errors.spt
```

`packets.spt` uses one full-duplex shifter and an external pin loopback to
exercise two packet boundaries and abort/restart. `packet_errors.spt` receives
UART frames from an independent peer, proving both clean and corrupt parity
are reported with the correct packet metadata. No RTL changes are needed.

## Byte-processing stages

An exported connection can configure up to two byte stages, in the order
bytes travel. TX runs FIFO -> stage 0 -> stage 1 -> shifter; RX runs shifter
-> stage 0 -> stage 1 -> FIFO. Omitted stages pass bytes unchanged.

```spatial
export packets send: host -> sender {
    checksum { algorithm: add, operation: generate }
    escape {
        delimiter: 0x7E, escape: 0x7D,
        mapped_delimiter: 0x5E, mapped_escape: 0x5D,
        prepend, append,
    }
}
export packets recv: receiver -> host {
    unescape {
        delimiter: 0x7E, escape: 0x7D,
        mapped_delimiter: 0x5E, mapped_escape: 0x5D,
    }
    checksum { algorithm: add, operation: verify }
}
```

These are the chip's existing fixed byte tiles, configured by the compiler.
They are also available on `export stream` connections. A transmit packet
connection supplies EOP to the stages; a receive connection needs a burst
shifter or a framing stage (`tag`/`unescape`). Checksum, escape and filter
stages require upstream packet boundaries, so their order is checked.
Byte framing allows ordinary UART shifters to carry packets without using
burst mode; see [`examples/byte_framing.spt`](examples/byte_framing.spt).

| Stage | Fields and behavior |
| --- | --- |
| `pass {}` | Bytes and EOP/ERR tags pass unchanged. |
| `escape { ... }` | Required `delimiter`, `escape`, `mapped_delimiter`, `mapped_escape` bytes. The two special bytes become escape-plus-mapped-byte. `prepend` and `append` default to 1; set either to 0 to disable that delimiter. |
| `unescape { ... }` | Same four byte fields. Delimiters terminate packets; escape codes are restored. Invalid or unfinished escapes mark a packet as erroneous. |
| `checksum { ... }` | Required `algorithm: add` or `xor`, and `operation: generate` or `verify`. Zero-seeded 8-bit checksums; additive generation appends the two's complement of the sum, XOR appends the XOR. Verification expects the total to be zero and retains the checksum byte in the returned data. |
| `tag { ... }` | `length: N` (0..255; zero disables length termination), `end: signal`, `error: signal`, all optional/default zero. End or length marks the last byte; an input EOP is preserved. Error is latched while collecting a packet. |
| `filter { ... }` | Required `value` byte, optional `mask` (default 0xFF). Keep an entire packet if its first byte matches under the mask; discard the entire packet otherwise. The address byte is retained. |

All byte fields are range checked. Escape and delimiter must differ; their
replacements must be distinct and cannot equal the delimiter. There are only
two stages in each direction per shifter, eight total, shown as `byte tiles`
in the resource report. Stage ordering is independent in each direction.
These settings are loaded before arming; runtime stage reconfiguration, stage
event names and context-specific byte settings are not exposed in this slice.
The hardware byte tiles themselves have no context banks.

Checksums here are 8-bit add/XOR operations, not CRC16/CRC32. The separate
bit-level `crc` block remains the path for those. Verification retains FCS;
filtering retains the address; neither implicitly strips protocol fields.
Empty delimiter-only frames produce no received packet, consistent with the
packet API's requirement for at least one tagged byte.

Examples:

- [`byte_framing.spt`](examples/byte_framing.spt): framing, escaping, additive checksums, malformed escapes and bad checksums, with an independent UART peer checking raw bytes.
- [`byte_filter.spt`](examples/byte_filter.spt): fixed-length packets and masked address filtering.
- [`byte_tag_gap.spt`](examples/byte_tag_gap.spt): packets terminated by a quiet interval on the wire.
- [`byte_tag_errors.spt`](examples/byte_tag_errors.spt): error tags from a fabric signal.
- [`byte_xor.spt`](examples/byte_xor.spt): XOR generation/verification and explicit pass-through.

## Stored-byte transfers and Ethernet transmit

`shifter.send(CONSTANT_BYTES)` is a controller operation. It stores a constant
byte list/string in the shared SRAM and streams it through the shifter's TX
FIFO using existing PX8 instructions. Identical byte tables are shared across
calls. The last byte is tagged EOP. It returns after enqueueing all bytes;
wait for the relevant shifter/protocol completion event before assuming the
wire is idle. It does not add framing or an inter-packet gap.

```spatial
const DATA = [0x00, 0xFF, 0x55, 0xA5]
export fn transmit_stored() {
    sender.send(DATA)
    wait sender.done
}
```

The operation claims that TX FIFO; it cannot share ownership with a host
stream or `bytes via` parameter. It uses the controller's loop counter and
data pointer, so it cannot be nested inside a runtime-counted loop. Transfer
bytes, instructions and configuration tables must fit together in 1 KB.
Runtime host data continues to use `bytes via`; `.load` remains the separate
operation for loading a manual shifter word. See
[`stored_bytes.spt`](examples/stored_bytes.spt) for a UART replay test with FIFO
backpressure and a one-byte transfer.

[`ethernet_tx.spt`](examples/ethernet_tx.spt) ports the existing digital
10BASE-T transmit demo to Spatial. Its `transmit()` function sends a stored
60-byte Ethernet frame (header and payload), with preamble/SFD and hardware
CRC32, between three 100 ns link pulses spaced exactly 16 ms apart. The core
clock is 40 MHz, with 2 clocks per Manchester half-bit. The final TP_IDL high
is 300 ns. The program fits in 433 SRAM bytes and uses all four timers, both
counters, all eight logic cells and the CRC; it has no receive implementation.

Context 0 connects the paired pins to the link-pulse path; context 1 connects
them to the frame encoder. Datapath state is reset while context 0 is still
active before switching to frame output, so a repeated call cannot expose a
stale CRC/tail state. The frame bytes come from SRAM rather than relying on
host service latency during the frame. `FRAME` is the expected header/payload;
`WIRE_FRAME` stores preamble/SFD plus those bytes, excluding FCS. Edit both and
recompile to change the stored frame. The compiler checks SRAM capacity.

This is a finite link-session demonstration, not an always-running link/MAC:
link pulses stop after the call returns. It does not implement receive,
collision handling, autonegotiation, arbitrary runtime frame loading or analog
drive circuitry. TD+ / TD- are digital `uio0` / `uio1`; external line drivers
and magnetics are required. The independent `ethernet_link` peer checks digital
Manchester cells, exact preamble, FCS against `zlib.crc32`, idle tail, pulse
width/spacing, expected frame/pulse counts, and the 40 MHz clock. Its optional
`pulse_period` argument permits explicitly accelerated pulse-gap tests; the
example uses the fixed real-time default of 640000 clocks (16 ms).

Long protocol tests can specify a per-blocking-step simulation budget:

```spatial
test "link session" step_timeout 60 ms {
    // attach the peer, call transmit(), and check its decoded bytes
}
```

The default remains 200000 clocks. The explicit budget must be between 1 and
40000000 clocks; it applies to blocking calls/reads, not total test duration
or wall time. Simulation polls these deadlines in 16-clock increments. A peer
may provide an optional `finish()` hook for end-of-test observation checks,
used here to reject missing pulses/frames.

```sh
cargo run -q -- run --test examples/stored_bytes.spt
cargo run -q -- run --test examples/ethernet_tx.spt
```

The real-time Ethernet tests simulate about 144 ms total and can take several
minutes. They cover one session, then two consecutive sessions to check reset
and replay behavior. Electrical interoperability remains unmeasured.

Additional Ethernet data/error cases (accelerated pulse gaps, real 10 Mb/s
bits) also run in CI:

```sh
python3 tests/ethernet_cases.py target/debug/spatial
```

They cover zero/one/alternating payloads and a seeded 400-byte payload, plus
wrong CRC polynomial, missing link pulses and wrong core clock.

For experimental topology graphs and explicit memory-bank timing comparisons,
see [the architecture laboratory](docs/architecture-laboratory.md). These
models report their assumptions and are not RTL or physical verification.

A `parallel` block may send different-length constant streams to the two
shifters. The controller interleaves their SRAM data, marks each stream's last
byte, and then drains the longer stream; FIFO backpressure can stall both.
`spatial model-graph FILE` reports the selected transfer schedule and exact
shared-SRAM image layout. See [the architecture laboratory](docs/architecture-laboratory.md)
for its scope and limits.

`spatial model-ir FILE` extracts logical protocol state machines without
allocating the current chip. `spatial model-protocol` compares their reachable,
minimized state requirements with a hypothetical control tile; see the
[architecture laboratory](docs/architecture-laboratory.md) for the exact
scope and examples.
