# Fabric communication experiments

This is a read-only architecture study, separate from ongoing I3C work. The
reference window-switch ASIC RTL is `bdd424dde7c6d70a184ca34e2ab159cef56c3ee0`;
the compiler is `33e9e96f884d6a5767dbd2976e9decdaeb5668f7`. Both were run from
clean archives, without the working trees' in-progress changes. The 3×5 fabric
has one SRAM reader and writer shared across two banks; the alternatives below
are experiments, not claims about the current ASIC.

## What is measured

`census.py` builds 16 protocol examples or components and two synthetic stream
stress programs for the current window
fabric and for a **hypothetical** window target with two shared stream pairs.
All 18 map on both models. This is a placement/routing witness, not a pin test
or proof of complete protocol compliance. Several examples are protocol
fragments; the SD example captures one byte per lane. `census-results.json`
records cell use, bit-net fanout, track use and word assignments.

| Example | Distinct cells | Routed track segments | Memory streams |
|---|---:|---:|---|
| UART | 5 | 1 | one TX, one RX |
| SPI controller | 10 | 3 | one TX, one RX |
| I2C read/write target | 7 | 9 | one TX, one RX, compare/gate |
| USB device example | 13 | 10 | one TX, one RX |
| Ethernet coded TX example | 8 | 1 | one TX |
| SD bounded capture | 8 | 5 | one RX; two other lanes use host-held registers |
| Synthetic 2 RX + 1 TX | 7 | 6 | one TX, one RX; one host-held RX |

Cells are unique physical placements, not operation counts. Track segments do
not include the area or congestion of a proposed second word network. The
synthetic test is a single fabric configuration running multiple data streams,
not evidence that any particular standard requires multiple independent links.

## Actual RTL versus an ideal host

At the mesh boundary, the existing test harness consumes host-held results every
clock. Under that idealized assumption, the synthetic two-RX/one-TX program
passes on the window RTL. The same compiled workload run on the complete
`bdd424d` chip **fails at the external host interface**: its receive register
overruns. The streams are UART-like, 3.125 Mbaud with a 50 MHz fabric clock.
The reverse synthetic case, one RX and two TX streams, **passes** its full-chip
test. These are tests of the supplied finite traffic and host polling routine,
not an exhaustive rate bound or a finding that all two-RX protocols fail.

The older two-pair prototype `7a20eff56a3aa4bf49c75f5a648d7d00a4282fd4` is a
historical **group-switch**, not window-switch, chip. Its mesh-boundary tests
pass both stress programs; their ideal host makes that weaker evidence than a
full-chip pin test. A new full-chip simulation of this historical revision did
not finish its simulator build and was stopped; it is not a measured result. No
window-switch plus two-pair RTL exists in this experiment.

## Bounded service model

`service_model.py` compares one shared pair, a pair pinned to each bank, and two
shared pairs that can reach either bank. Each bank grants one request per cycle,
with round-robin arbitration; modeled read return is two cycles, each stream
FIFO has depth two, and extra host registers hold one byte. A host transaction
is idealized to one operation every 80 or 400 clocks with no additional latency.
Streams cannot stall. TX buffers begin prefetched. Each result samples phase
offsets, not all possible phases; assignments are fixed rather than an optimal
placement search. The model does not include timing, pin limits, descriptor
loading, hardware endpoint routing or physical cost.

With a 400-clock host period, 80 bytes per stream, and the sampled phases:

| Traffic | Shared pair | Two bank-pinned pairs | Two shared pairs |
|---|---:|---:|---:|
| One TX + one RX, byte period 32–264 clocks | 0 missed | 0 | 0 |
| Two RX + one TX, period 160 clocks | 48 missed | 0 | 0 |
| Two TX + one RX, period 160 clocks | 48 missed | 0 | 0 |
| Three RX, period 480 clocks, **continuous hypothetical** | 64 missed | 0 | 0 |
| Three RX, one byte each, matching bounded SD shape | 0 missed | 0 | 0 |

Each number is the worst sampled phase and a missed count can combine streams.
The continuous SD-rate row is an extrapolation, not the existing SD example.
The USB-rate and Ethernet-rate synthetic traffic are service stressors, not
full protocol simulations or a claim about USB full duplex. At a modeled
80-clock host service period, the three-stream cases do not miss bytes. These
results show a potential endpoint bottleneck and do not prove the best bank
topology. `test_service_model.py` checks conservation, FIFO credit limits and
selected expected outcomes; `service-results.json` preserves that sweep.

A follow-up host-service interval sweep (`host_service_sweep.py`) sampled 17
intervals from 16 to 400 clocks, two 160-byte RX/TX stress cases, five endpoint
and bank topologies, and six declared byte phases (170 rows). In this idealized
model, one shared pair loses no bytes through a 160-clock host operation, then
loses 27 bytes at 192 clocks and 96 at 400. Two pairs per bank and both
placements of two shared pairs lose no bytes through 400 in the sampled cases.
This is an upper bound: host service is still modeled as one zero-extra-latency
byte operation, unlike the multi-command chip host poll. It therefore does not
override the observed 2-RX/1-TX chip-pin overrun. The full output is in
`host_sweep_results.json`.

For a real host-link timing sample, the window RTL ran the compiled
`combo_srx23_srx64_srx37` program, which has two host-held receive streams and
one SRAM-writer stream. The selected `chip_compiled_programs` pin regression passed its finite
traffic tests. The separate I3C function was filtered to a no-op in this
`CHIP_PROGRAM` run. Optional tracing in
`test/cocotb_tests/test_chip.py` recorded 69 receive polls: median 59 clocks,
p90 160, maximum 200 at the 50 MHz fabric clock; five polls exceeded the
160-clock byte period of a 3.125 Mbaud 8N1 stream, and no receive overrun
occurred in this bounded run. This is useful host-loop timing evidence, but it
does not replace a continuous 2-RX/1-TX stress trace: the tested traffic is
finite and had no overrun. The trace and parsed summary are
`rtl_host_trace.log` and `rtl_host_trace_summary.json`.

The exact `streams_rx2.spt` case is now compiled and run on the candidate-4
window RTL. Its mapping routes `recv0` through the SRAM writer, `recv1` to the
host-held RX register at cell 9, and `send` through the SRAM reader. At 3.125
Mbaud with a 50 MHz fabric clock, the pin test **reproduces the overrun**: five
host polls take 136, 156, 240, 198 and 188 clocks; the final poll reads overrun
mask `0x0200` at cycle 1782. Three of the five poll durations exceed one
160-clock UART byte. The separate I3C test entrypoint was a filtered no-op in
this selected-program run. Full simulator log and parsed poll data are
`rtl_streams_rx2_trace.log` and `rtl_streams_rx2_trace_summary.json`.

This isolates the observed loss to the second RX's host-held one-byte path
under concurrent TX/host traffic. The first RX is already on the SRAM writer;
the next RTL comparison should route both RX streams to independent writer
endpoints and compare that against a deeper host-held FIFO. Neither alternative
has been implemented or measured on this window RTL yet. A second endpoint
will still share a single-port SRAM bank unless arbitration or banking changes.

## Architecture implications and unresolved work

The useful abstraction is a connected graph of concurrently operating,
stateful hardware blocks, including feedback and conditional events. A control
flow graph is useful *inside* stateful control blocks and for host transactions;
it does not represent the whole running fabric. A shifter and timer can run
at the same time, while a receive result goes to a compare tap, control logic,
and/or memory. Fixed routes plus local state support both task and pipeline
parallelism, but do not imply universal FIFO backpressure on every bit wire.

An additional stream endpoint is a plausible way to preserve concurrent
progress without having the host service every byte. It need not turn the mesh
into a NoC or force a single global allocator: compare per-bank local endpoints,
shared endpoints, and smaller alternatives such as a local FIFO or direct PE
handoff. A finite FIFO alone only absorbs bursts if the long-term host drain
rate is lower than the receive rate. Measure bank conflicts, buffer bounds, data-dependent response
latency, bit and word routing, area and post-route timing on the **window**
chip. First reproduce the RX stress and a real protocol-driven case on each
candidate; account for host polling and limited physical pins.

Prior physical figures in `experiments/arch_study/README.md` are for the older
group-switch chip: its two-pair variant added about 5% standard-cell area and
failed setup and hold in that run. They do not predict the window-switch
variant's result. I3C's data-dependent address handling and turnaround timing
should be added from a stable version of the ongoing independent work; no
uncommitted I3C files were modified or interpreted here.

## Reproduction

Run `python3 test_service_model.py` and `python3 service_model.py --output
service-results.json` from this directory. `census.py --repo CLEAN_CHECKOUT
--output census-results.json` needs that checkout's built Rust frontend and
CIRCT bridge, with `PYTHONPATH`, `SPATIAL_FRONTEND`, `SPATIAL_CIRCT_LIB`, and
the CIRCT library path set as in the normal compiler setup. RTL pin tests use
the archived chip's `test/Makefile`, `CHIP_PROGRAM=streams_rx2` or
`streams_tx2`, and compiled artifacts from the matching target. Keep the
compiler, target contract, and RTL revisions paired.
