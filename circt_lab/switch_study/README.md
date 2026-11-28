# Shared switches and SRAM as a fabric resource (study, 2026-11-28)

Baseline: the actor chip `mesh_3x5_A3B` (RTL repository, `src/project.v`;
ACTOR_FABRIC.md sections 13-14). Nothing here replaces it: these are
compiler-level models, a calibrated area model and two small RTL
syntheses. Workload: the 26 programs the chip must run
(`test_fabric_lower.MUST_COMPILE_LOGIC`), lowered exactly as
`fabric_build.build` lowers them.

Reproduce (from `circt_lab/`):

```
python3 switch_study/sweep.py [variant ...]      # place + route every program per variant
python3 switch_study/area.py                     # interconnect area per variant
YICES=<oss-cad-suite>/bin/yices-sat python3 switch_study/exact_fail.py VARIANT N K prog ...
python3 switch_study/census.py                   # PE kinds and memory streams per program
python3 switch_study/nocrc.py                    # the chip without its second CRC
```

## Part 1. A switch shared by a neighbourhood of PEs

### 1.1 The current switch (measured)

Per position (`ctx_switch`, one context on the actor chip):

| | count | selector | cfg bits |
|---|---|---|---|
| track outputs | 16 (4 sides x 4 tracks) | 8:1 (0, 4 locals, straight, 2 turns; turn rule) | 3 each |
| sinks | 6 (8 in a logic cell) | 22:1 (0, 1, 4 locals, 16 incoming tracks) | 5 each |

Synthesis on the CI liberty, interior cell: 3,468 um^2 of selector
logic (8-sink: 4,187) + 78 latches (2,122) = ~5,590 um^2. The sinks
are 60% of the logic (a 22:1 sink selector 319 um^2, an 8:1 track
selector 94). Whole chip (model, calibrated below): 247 selectors, 883
configuration bits, **63.2k um^2 of interconnect** (~17% of the chip's
376k), 176 inter-switch wires of one pitch.

Use by the workload (PathFinder, the compiler's router): every program
routes on its first to third placement; the most track segments any
program uses is 56 of 176 (`usb_device_in`); the longest route is 5
hops (`jtag`, `usb_device`, `usb_device_in`). The mesh is
over-provisioned for this workload.

Area model: `mux_cal.txt` is a synthesis of banks of W:1 configurable
selectors (logic + ceil(log2 W) latches at 27.2 um^2) on the CI liberty;
it predicts the real switch's logic within 1.4% (3,420 vs 3,468) and the
candidate group switch below within 1.3% (`grp.v`: 16,447 model vs
16,654 synthesized).

### 1.2 Candidate: a shared switch per 2 x 2 group (and its variants)

`cluster_rrg.ClusterRRG(contract, gw, gh, T)`:

```
   PE0  PE1 |  PE2  PE3 |  PE4          one switch per group (G), at its
     \  /   |    \  /   |   |           centre; groups are gw x gh PEs
      G0 ===T=== G1 ===T=== G2          (ragged at the edge of 3 x 5)
     /  \   |    /  \   |   |
   PE5  PE6 |  PE7  PE8 |  PE9          === : T wires each way between
------||----+-----||----+---||----          neighbouring groups
   PE10 PE11|  PE12 PE13|  PE14
      G3 ===T=== G4 ===T=== G5
```

Ports of a group switch with P PEs: inputs = every local output of the
P PEs (4 each) + T wires from each neighbouring group; outputs = every
sink of the P PEs (each PE keeps its own 6 or 8 sink selectors) + T
wires to each neighbouring group.

- Each sink selects any local output in its group (0 wire hops) or any
  wire entering the group. Each outgoing wire selects any local output
  in the group or any wire entering from another side (pass-through, no
  U-turn).
- Every selector is independent, so the switch is a crossbar, not a bus.
  Any number of connections inside the group run at once (each sink has
  its own selector), plus T per side to and from other groups.
- Independent PE assignment is kept by construction: positions, kinds
  and the placer are unchanged and each PE keeps its own sinks. PEs
  sharing a switch are not ganged: no lane, no common state, no common
  enable. The only thing they share is the T wires per side.

Static routing and locally executing stateful PEs are unchanged; a
control actor's combinational outputs and its timing cut (`actor_cut`)
carry over (a sink selecting a local in its own group closes the same
kind of structural loop it can today).

### 1.3 Sweep (26 programs; same lowering, placer and router)

| variant | interconnect | routed | worst path: mux levels / wire pitches / hops | fails |
|---|---|---|---|---|
| **mesh, 4 tracks (chip)** | **63.2k** | 26/26 | 19.5 / 5.0 / 5 | |
| mesh, 3 tracks | 49.6k | 24/26 | 19.2 / 5.0 / 5 | i2c_target, i2c_uart_tx |
| mesh, 2 tracks | 35.8k | 19/26 | 18.8 / 5.0 / 5 | I2C x3, USB x3, ethernet_tx_coded |
| 2x2, T=4 | 52.3k | 26/26 | 16.9 / 5.5 / 3 | |
| **2x2, T=3** | **42.5k** | **26/26** | 19.3 / 6.5 / 4 | |
| 2x2, T=2 | 34.7k | 23/26 | 18.2 / 6.5 / 4 | i2c_target_rw, i2c_uart_tx, usb |
| 2x1 pairs, T=4 | 60.0k | 26/26 | 19.5 / 6.0 / 4 | |
| 2x1 pairs, T=2 | 32.8k | 24/26 | 20.6 / 7.0 / 5 | usb, usb_device |
| 1x2 pairs, T=2 | 32.1k | 19/26 | 20.4 / 5.5 / 5 | I2C x3, usb, usb_device |
| 2x2, T=2 + direct links | 39.6k | 25/26 | | usb |
| 2x2, T=3 + direct links | 47.9k | 26/26 | | |

Mux levels = sum of log2(selector width) along the worst source-to-sink
path (a delay proxy); wire pitches count group-to-group wires only (a
2x2 group adds about 1 pitch at each end: PE to group centre).

Timing-critical programs on 2x2 T=3 vs the mesh (mux levels / hops):
i2c_target 16.3/3 vs 16.5/4, usb_device 19.3/4 vs 19.5/5,
usb_device_in 14.5/3 vs 19.5/5, jtag 16.1/3 vs 19.5/5, swd 8.5/1 vs
13.5/3: no worse in mux delay, fewer wire hops; each hop is a longer
wire (about 2 pitches).

**Router failure or resource limit.** `exact.py` decides routability of
one placement exactly (SAT over the routing graph, bounded at K graph
steps, yices). All failures above are UNSAT on the 10 (mesh T=3: 20)
best placements the placer offers: they are resource limits for those
placements, not PathFinder misses. This is evidence, not a proof over
every placement. (A first version of the encoding lacked "reached stays
reached" and reported 3-track I2C as routable; the emitter's
independent field check caught it. The fixed encoding agrees with
PathFinder on the baseline, e.g. i2c_target UNSAT on placement 1,
routable on 3.)

**The turn rule.** The sweep above lets a group wire pass any incoming
wire through. In hardware that closes structural loops around a square of
groups, which LibreLane's synthesis checks reject. The candidate
therefore uses the mesh's rule: a wire keeps its track index, goes
straight, or turns onto a vertical output only for t < split.

| variant | interconnect | routed | worst path |
|---|---|---|---|
| 2x2, T=3, split 1 | 40.5k | 26/26 | 13.1 / 5.0 / 3 |
| 2x2, T=3, split 2 | | 25/26 (i2c_target_rw) | |
| 2x2, T=4, split 2 | | 26/26 | |

With placement in group distance (`fabric_group.GroupRRG.manhattan`),
every program places within 279 tries (i2c_target_rw; most on the first).

### 1.4 What is gained and lost

Gained (2x2, T=3 against the chip):
- 20.7k um^2 less interconnect (-33%; ~5.5% of the chip), 373 fewer
  configuration latches (510 vs 883).
- 56 -> 42 inter-switch wires per direction set; each PE's 4 locals and
  6-8 sinks go to one point instead of 32 track wires per position.
- Any PE reaches any other in its group in zero wire hops, with any
  number of simultaneous connections; long routes take fewer hops.
- Better per area than simply removing tracks: at ~42k it routes 26/26
  where a 3-track mesh (49.6k) routes 24/26.

Lost or at risk:
- Group-boundary capacity: 3 wires each way per 2-PE side, where the mesh
  has 8. Traffic across the chip (an io at one edge to a CRC at the
  other) competes for them. The workload fits; a denser future one may
  not. T=2 shows the cliff (three programs proven out on their best
  placements).
- Wire length: a group switch sits at the group centre, so a PE's locals
  and sinks run about one pitch to it. Concentration: 16 locals + 24
  sinks + 6-12 group wires meet at each group switch, a possible
  routing hotspot that only a placed-and-routed run can rule out.
- 3 x 5 does not tile by 2 x 2: two of six groups are 2 x 1 and two are
  1 x 2 or 1 x 1, so capacity is uneven. A 4 x 4 or 3 x 6 grid tiles
  cleanly.
- Which PEs share a switch is fixed by geometry, so the PE mix per
  group matters (a group of four timers serves no shifter).
- Compiler: the routing model is done (`ClusterRRG`); emit, the
  configuration encoding and the checker are not.

Partial sharing (2x1 or 1x2 pairs) is dominated: pairs at T=4 save only
3k, and pairs at T=2 lose 2-7 programs. Direct links on top of a group
cost more than one more group wire: T=3 alone (42.5k) beats T=2 with
direct links (39.6k, 25/26) and T=3 with direct links (47.9k).

### 1.5 Recommendation

Proceed to one RTL experiment, behind a parameter, with the chip kept as
the baseline:

1. RTL: `mesh` GROUP=2x2, T=3 (`grp.v` generalized to ragged groups and
   placed per group); the configuration layout and `mesh_cfg.used()` per
   group selector.
2. Compiler: `ClusterRRG` as an architecture option; emit and
   `ConfigSim`/`check` for the group encoding; contract
   `mesh_3x5_A3B_G22`.
3. The 26 programs at the mesh's pins (`Makefile.mesh`) and the chip's
   pins, then synthesis area against A3B, then a GDS run on its own
   branch: utilization, global-routing congestion around the group
   switches, detailed-routing time and violations, and signoff setup and
   hold against the A3B run, with the same SDC discipline (no timing
   relaxations to obtain a pass).

Stop if the routed run shows congestion at the group centres or a worse
signoff than A3B. In that case the next cheapest area lever is a 3-track
mesh with the I2C programs re-placed by a stronger (exact) placer; the
two 3-track failures are resource limits only for the placements tried.

## Part 2. SRAM as an explicit fabric resource

### 2.1 Facts

- Macro `RM_IHPSG13_1P_1024x8_c2_bm_bist`: **146.88 x 336.46 um**
  (49,419 um^2), single port, one 8-bit access per clock. Two on the
  chip, at the die's left and right edges (x = 42 and 1,535.28 um, y = 81),
  die 1,724 x 711 um.
- A PE position averages ~269 x 234 um (the grid between the macros,
  5 x 3). A macro is 0.55 positions wide and 1.44 tall (rotated: 1.25
  wide, 0.63 tall), so it fits no single position.
- Today: one stream reader (5.1k um^2) and one writer (4.8k um^2), each
  with a 2-byte FIFO, plus the host, arbitrate round-robin per bank
  (`grid_stream_memory.v`). The word network carries reader bytes to one
  tx shifter and one rx shifter's bytes to the writer, chosen by
  `rx_cell`/`tx_cell` (any cell: a 15:1 byte multiplexer).
- Bandwidth is not the limit. One bank serves 50 MB/s at 50 MHz; USB
  full speed needs 1.5 MB/s and 10BASE-T 1.25 MB/s. Even three clients on
  one bank get 16 MB/s each.
- The limit is endpoints: at most one transmit stream and one receive
  stream on the whole chip. In the census, 6 of 26 programs run both at
  once (uart, loopback, i2c_target_rw, spi_target, ps2_host, the USB
  device pair); none can run two transmit or two receive streams.
- PE census (most used per program, of the chip's): io 2/2, shifter 2/2,
  timer 5/5, logic 3/3, **CRC 1/2**. With the second CRC (cell 8) made
  switch-only, all 26 still place and route (`nocrc.py`). It is the
  redundant PE: 23.9k um^2 of logic.

### 2.2 Three organisations

**(1) Today: banks beside the grid, one shared stream pair**

```
 +------+ +----+----+----+----+----+ +------+
 |      | | 0  | 1  | 2  | 3  | 4  | |      |
 | SRAM | +----+----+----+----+----+ | SRAM |
 |  A   | | 5  | 6w | 7  | 8  | 9  | |  B   |
 |147x  | +----+----+----+----+----+ |147x  |
 | 336  | | 10 | 11 | 12 | 13 | 14 | | 336  |
 +--+---+ +----+-^--+----+----+----+ +---+--+
    |            |  word network (escape/compare/gate/split)
    +-- RR arb --+--- reader --> tx shifter (any cell)
    +-- (host) --+<-- writer <-- rx shifter (any cell)
```

- Access path: bank -> arbiter -> reader FIFO -> word network -> the tx
  shifter's FIFO (and the reverse for receive).
- Arbitration: round-robin per bank among host, reader and writer. A
  stream may cross banks; the reader drains in-flight reads at the
  crossing.
- Simultaneous use: 1 read stream + 1 write stream + host, one access
  per bank per clock.
- Latency: SRAM read 1 clock + arbitration (up to 2 waits) + FIFO.
- Buffering: 2 bytes per stream.
- Compiler sees: one reader, one writer, a reach list.
- Routing: bytes travel from the edge macros to wherever the shifter is
  placed, up to ~1.4 mm.

**(2) SRAM as a grid position with local stream actors**

```
 +----+----+----+----+-----------+
 | 0  | 1  | 2  | 3  |  M (bank B: macro 336 x 147 rotated
 +----+----+----+----+  + reader + writer + switch), 1.25
 | 5  | 6w | 7  | 8  |  positions wide, rows 0-1, breaks the
 +----+----+----+----+-----------+  column pitch
 | 10 | 11 | 12 | 13 | 14 |
 +----+----+----+----+----+
```

- A memory kind M. Its locals are events (data available, region done,
  packet end), its sinks are controls (start, advance, stop), and a
  direct byte link reaches an adjacent shifter.
- Each bank owns its reader and writer, so there are two transmit and
  two receive streams on the chip. The single port is still shared:
  reader, writer and host, one access per clock.
- Latency drops (no word-network crossing for an adjacent shifter).
- The compiler must place stream shifters next to M, and each bank holds
  only its own streams.
- Physically costly: the macro fits no position. It blocks metal up to
  its obstruction layers in the middle of the mesh, so tracks route
  around it, and it breaks the regular pitch and the SRAM power-stripe
  arrangement the GDS flow depends on (`check_gds_config.py`). Interior
  placement trades grid regularity for locality the workload does not
  need.

**(3) Hybrid: banks stay at the edges; each bank gets local stream actors and an edge port into the mesh**

```
 +------+ +----+----+----+----+----+ +------+
 | SRAM |=| 0  | 1  | 2  | 3  | 4  |=| SRAM |
 |  A   | +----+----+----+----+----+ |  B   |
 | rdA  |=| 5  | 6w | 7  | 8* | 9  |=| rdB  |
 | wrA  | +----+----+----+----+----+ | wrB  |
 +------+ | 10 | 11 | 12 | 13 | 14 | +------+
    =  : the edge cells' outward switch ports (today pruned
         selectors facing the die edge) carry the bank's
         events/controls; bytes go by the word network or a
         direct link to an adjacent shifter.
    8* : the redundant CRC, made switch-only to pay for rdB/wrB
```

- Each bank has its own reader and writer beside its macro (+1 pair,
  ~10k um^2), and the word network gets a second source/sink pair.
- Stream control reaches the mesh through the column-0 and column-4
  cells' outward track ports. These are switch selectors synthesis
  removes today because nothing lies beyond the edge; they come back
  only where a bank uses them.
- Arbitration stays per bank, but a bank now serves its own streams
  first. With each program's streams placed on different banks, the
  reader and writer never contend.
- Simultaneous use: 2 transmit + 2 receive streams; a stream stays
  within its bank (1 KB each).
- Latency is today's, or less for a shifter in column 0/4.
- Buffering: 2 bytes per stream (enough at these rates).
- Compiler sees two memory endpoints with fixed edge positions and a
  locality cost; the placer prefers stream shifters near their bank.
- Area: +10k (stream pair) + a few k (word-network endpoints) - 23.9k
  (spare CRC logic) = net about -10k.
- Physically: macros, power stripes and the grid stay where they are.

### 2.3 Configuration images in SRAM

A bank could hold configuration images: the A3B vector is ~400 bytes
(with PE_HELD, plus ~30 PE register words), so two per 1 KB bank. A
small loader (a reader-sized engine, ~5k um^2) would copy an image into
the configuration store at setup, about 4 clocks per byte, ~32 us. Over
the host link it takes several host commands per byte. That buys fast
setup and switching between stored programs. It does not remove a single
configuration latch: switches, LUTs and timers read their bits in
parallel on every clock, and a byte-per-clock macro cannot supply that
without time-multiplexing the fabric, which would cost protocol latency.

### 2.4 Tests that would expose bandwidth or locality problems

- Two concurrent transmit streams (e.g. two UARTs sending from memory,
  or I2C target -> memory -> UART while UART -> memory): fails on (1),
  possible on (2) and (3). This is the capacity test.
- All three clients on one bank at full rate (reader, writer and host
  polling), with an underrun/overrun flag on the 2-byte FIFOs at each
  protocol's rate: confirms the single port is not the limit.
- A stream that crosses banks mid-packet while the other stream is
  active (the reader's drain-at-crossing).
- Locality: signoff paths from the macro through the stream engine and
  word network to a shifter at the far side of the die, once the second
  stream pair exists.

### 2.5 Recommendation

The smallest experiment that answers "more usable capacity, flexibility
or feasibility?" is (3), in two steps:

1. Compiler only. Model two bank endpoints (a reader and a writer per
   bank, fixed at the left/right edges) and add two workloads that need
   two concurrent transmit or receive streams. Count what compiles on
   (1) vs (3).
2. RTL. A second reader/writer pair, rx/tx cell selection per bank, and
   cell 8 switch-only. Run the 26 + 2 programs at the pins and synthesis
   area; a GDS run only if both hold.

(2) is not recommended: the macro does not fit a position. Moving it
into the grid costs regularity and power-grid work for locality the
measured bandwidth does not need.
