# The spatial programming model for protocols: what to borrow (2026-11-28)

The question: Spatial, RipTide and other spatial or dataflow programming
models. What can they do for `.spt` and this compiler, what can't they, and
how should the frontend serve both spatial mapping and the space of
protocols? The evidence comes from the actor chip (`mesh_3x5_A3G`, GDS
passed) and its 26 programs, plus the held-out matrix (`circt_lab/heldout`).

## 1. What a protocol program is (and an accelerator program is not)

A protocol program has **two contracts** (ACTOR_FABRIC.md):

- **Wire-timed events.** Edges, ticks and samples whose *time at the pin*
  is the specification: a bit lasts BIT clocks, an ACK starts within a
  turnaround, a sample is mid-bit. Latency is fixed and part of the
  meaning. A late answer is wrong even if its value is right.
- **Elastic streams.** Bytes between the host, SRAM and the shifters, where
  only order and values matter. They need bounded buffering, not timing.

Accelerator languages are built for the second contract and throughput
(initiation interval). Protocol hardware is mostly the first contract,
with small, irregular control and bit-level coding. That split decides
what each model can contribute.

## 2. The models

### Spatial (Koeplinger et al., PLDI 2018)

Untimed nested controllers (`Foreach`, `Reduce`, `FSM`, `Stream(*)`) with
explicit memory templates (`SRAM`, `FIFO`, `RegFile`, `LineBuffer`, `DRAM`),
`StreamIn/StreamOut` buses to pins, an `Accel` scope dividing host from
accelerator, and design-space parameters (`default (min, max)`) that its
compiler explores (HyperMapper). It targets FPGAs and the Plasticine CGRA
from one source.

**Helps:**
- **Memories as typed, compiler-managed templates.** The compiler chooses
  banking and buffering from access patterns. This is the model for SRAM
  as a grid resource (task 11): a program declares a FIFO or a buffer, and
  the compiler binds it to a bank and stream actors. Today it hardcodes
  one reader and one writer.
- **Design-space parameters in the language.** `const BIT = 64 cycles` is
  a point. A family (`bits in 5..8`, `parity in {none, even, odd}`) is a
  parameter space. The held-out generator is exactly this, written outside
  the language. Making it a language feature makes "every member of the
  family compiles" a checkable claim.
- **One source, several targets.** We already keep contracts (A3B, A3G)
  as targets of one source; Spatial confirms that pattern.
- **The host/accelerator split** (`Accel`, `ArgIn/ArgOut/HostIO`). This
  corresponds to our exported streams, functions and host plans.

**Cannot help:**
- Spatial is untimed by design. Its compiler guarantees functional
  equivalence and "makes no guarantees about the relative timing" within
  unrolled bodies. A protocol's meaning *is* its timing at the pin.
  `Stream(*)` is a throughput loop with no notion of a bit time, a
  turnaround or a sample point.
- No bit-level line coding (NRZI, stuffing, Manchester) or open-drain
  wires.
- Its scheduling (pipelining by II) optimises throughput. A protocol needs
  bounded, compensated *latency* per event path.

### RipTide (Gobieski et al., MICRO 2022)

An energy-minimal CGRA compiled from C via LLVM to ordered dataflow.
Control flow becomes dataflow operators (steer, carry, invariant, merge,
order), and RipTide runs those **in the NoC routers**, not in PEs, so PEs
do arithmetic only. The NoC is statically routed, and firing is elastic.

**What it shows us, measured** (`circt_lab/heldout/lut_census.py`, 26
programs on A3G):

| LUT function | count |
|---|---|
| 1 input (wire, not, wire with enable = steer) | 8 |
| 2-input gate (and, or, nor, and-not) | 17 |
| subtotal: RipTide-style glue | 23 of 50 (46%) |
| mux (3-input selection) | 4 |
| other 3- and 4-input functions | 23 |
| (cells in control-actor mode) | 10 |

So RipTide's premise holds here: half the LUT work is glue. But:

- **It frees LUTs, not cells.** `usb` would need 2 logic cells instead
  of 3. `i2c_target_rw` still needs 3: two control actors and one LUT
  cell, and a cell is in one mode or the other. No logic cell (~23k um^2
  with its latches) can be removed on today's workload.
- **In-switch ops cost timing or area.** RipTide's ops are combinational.
  On A3G the worst setup path already runs through the group switches with
  +0.17 ns of slack. Static timing sees every structural path through a
  gate in the switch, whatever the configuration, so combinational ops
  would erase that margin. A registered op is ~1.25k um^2 per slot (two
  32:1 selectors, a 2-bit op and a flop), ~15k for two per group. That
  buys headroom only, and it has the same one-clock lag as a LUT.
- **The free version.** Fuse steering into the consumer. A timer has
  `run: x until y`, a LUT has an enable, and a shifter has start and shift
  inputs. A compiler pass that absorbs `wire+enable` and `and` LUTs into
  the consumer's enable or run select is RipTide's idea with no new
  hardware. Measure it first. Add hardware glue slots only if the
  held-out matrix shows LUT capacity is the binding limit.
- **Ordered dataflow is the right semantics for the elastic contract.**
  Tokens, order and backpressure: streams, SRAM FIFOs and the word network
  should be specified this way.

**Cannot help:** RipTide has no time. Its firing is elastic, which is
correct for our streams and wrong for every wire-timed path. It is also
compiled from C, which can't say "sample at mid-bit".

### Synchronous languages (Esterel, Lustre/SCADE, Céu)

Logical time: every reaction completes within a tick, with `await`,
`every`, `abort` (preemption) and parallel composition, all deterministic.

**Helps:**
- This is the semantics of our wire-timed contract.
  `run: x until y`, `start: rx.fall` and `on E -> S` are already
  Esterel-like.
- Their **causality analysis** is what our control actors need. A
  combinational actor output routed back to an actor input is a
  zero-delay cycle. The mapper refuses it today, ad hoc. Esterel's
  constructive semantics says which programs are causal, at the source.
- Preemption (`abort ... when`) is the right primitive for resets, aborts
  and bus errors, which we express with extra flags today.

**Cannot help:** no notion of resources, placement or physical latency.
The logical tick is not a wire time; we must still compensate path
latency.

### Calyx (ASPLOS 2021) and Filament (PLDI 2023)

- **Calyx:** an accelerator IR with explicit control and *static*
  (latency-sensitive) and *dynamic* (latency-insensitive) groups in one
  program. These are our two contracts. Its lowering proves which parts
  may be scheduled freely.
- **Filament:** timeline types. A port's type says in which cycles its
  value is valid, and the checker proves pipelines meet those timelines.

**Helps:** the most direct model for "times are at the pins".
- Give every event a timeline relative to a pin
  (`rx_bit.tick @ rx.fall + BIT/2`).
- Let the compiler *prove* each compensated path, instead of checking at
  simulation.
- Report a late ACK at compile time.

**Cannot help:** no bit-level coding, no host protocol, no mapping.

### Kahn process networks and synchronous dataflow (StreamIt, Ptolemy)

**Helps:**
- Elastic streams with known rates (a shifter emits one byte per 8 or 10
  bits) give static FIFO depths and deadlock freedom.
- This sizes our 2-byte FIFOs and SRAM regions by proof, not by test.

**Cannot help:** wire time.

### P4 and parser DSLs

**Helps:**
- Packet protocols (USB PIDs and addresses, Ethernet headers) are parse
  graphs: match fields, branch, extract.
- The USB device has no address match because the word network has one
  compare tap. A parse-graph view counts taps per packet layer and turns
  that into a stated resource bound, or a reason to add a tap.

**Cannot help:** below the byte. Line codes, clocks and timing.

### Bluespec and Kôika (guarded atomic rules)

**Helps:**
- Shared resources (host port, word network, SRAM bank) with explicit
  rule conflicts and scheduling.
- This is how arbitration for a second stream pair should be specified.

**Cannot help:** spatial mapping and pin timing.

### Halide (algorithm and schedule separation)

**Helps:** the frontend's biggest structural gap.
- Today mapping choices are hidden retries in the compiler: `prefer_lut`
  when the first lowering doesn't route, actor vs LUT, timer vs counter.
- Halide separates *what* (the protocol) from *how* (the mapping
  schedule). A schedule makes the choice explicit, searchable and
  reportable, and it makes the matrix's "mapping gap" class actionable:
  a failure names the schedule choice that would have worked.

## 3. What makes the frontend fit both spatial mapping and protocols

1. **Contracts as types.**
   - Every signal is either `event @ timeline` (wire-timed, Filament-style:
     its time relative to a pin) or `stream<T>` (elastic, KPN/RipTide
     ordered dataflow).
   - Mixing them needs an explicit boundary: a shifter, a sample, a FIFO.
   - The compiler proves timelines per path. It compensates latency today
     but only checks it at the pins, in simulation.
2. **Protocol families, not programs.**
   - Language-level parameter spaces (Spatial's DSE parameters).
   - A library of composable protocol parts: `frame`, `line_code`, `crc`,
     `handshake`, `turnaround`, `parse graph`.
   - The held-out generator becomes the language's own enumeration, and
     coverage is a claim over a family: "every `async_serial(bits 5..8,
     parity *, stop 1..2, bit >= B_min)` compiles and passes".
3. **Schedules separate from algorithms** (Halide).
   - `map` hints and search over LUT/actor, timer/counter and placement.
   - Every refusal states what it tried.
4. **Glue as an IR level** (RipTide).
   - Lower conditions to steer, merge and gate operators first, then
     choose per operator: fuse into the consumer's enable (free), a LUT,
     or (if ever built) a switch glue slot.
   - This also gives causality checking (Esterel) a natural home.
5. **Stated bounds in every "impossible"** (the gap framework).
   - **hardware:** resource counts, or an exact router finding no routing
     on N placements within K steps;
   - **mapping:** an exact router or a hand configuration succeeds where
     the compiler fails;
   - **language:** the frontend can't say it;
   - **timing:** it compiles but is late at the pin.
   - `circt_lab/heldout/run.py` implements this classification.
6. **Spec-driven reference peers.** Each family's peer is written from the
   family's spec (`test/peers/serial.py`), not from the program, so the
   matrix referees the chip with something the compiler never saw.

## 4. What none of them covers

- **Clock recovery and drift:** a USB host or a UART at ±2% baud.
- **Open-drain and wired-AND electrical behaviour:** I2C stretching and
  arbitration.
- **Host-latency tolerance of host-sequenced functions.**

These stay protocol-specific. The matrix tests them with peer options
(drift, stretch, host delay) rather than language features.
