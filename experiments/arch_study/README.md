# A3H limits: independent SRAM streams and switch topology (study, 2026-11-30)

Baseline: the registered-actor A3H chip (RTL `experiment/blank-fill`
2634bc4/3bfb547; GDS, gl_test and precheck pass; GDS run 46367538911).
Nothing here changes it: the compiler models below run beside it, and RTL
candidates go on their own branches.

Reproduce (from `backend/`):

```
python3 arch_study/variants.py                  # the switch variants: wires, selector widths, loop check
python3 arch_study/area.py                      # interconnect area and configuration bits per variant
python3 arch_study/sweep.py single  VARIANT     # the 29 chip programs, one at a time
python3 arch_study/sweep.py combos  VARIANT     # held-out family 3 (seed 11, 90 that fit A3H's PEs)
python3 arch_study/sweep.py combos2 VARIANT     # a second sample (seed 12, 210 that fit)
python3 arch_study/streams_demand.py 200 11     # stream-port demand of the combinations
python3 <rtl>/../place_attr.py RUN_DIR OUT.json # where each cell and switch was placed (see below)
```

## 1. The switch topology as built

### 1.1 Logical connections (src/mesh.v GROUP=1; fabric_group.GroupRRG)

```
  cell (kind)        group switches (2 x 2 blocks, ragged at the edge)
   0 sh   1 L  |  2 I   3 L  |  4 T            G0 = {0,1,5,6}   G1 = {2,3,7,8}   G2 = {4,9}
   5 sh   6 C* |  7 sh  8 T  |  9 I            G3 = {10,11}     G4 = {12,13}     G5 = {14}
  -------------+-------------+------
  10 T   11 T  | 12 L  13 T  | 14 T            * cell 6: the word port (reader/writer)
```

- A member's sinks (6, or 8 for a logic cell) each select, through their own
  5-bit selector, any local of their group (4 per member) or any wire
  entering the group.
- Between edge-adjacent groups there are T = 3 wires each way: G0-G1, G1-G2,
  G0-G3, G1-G4, G2-G5, G3-G4 and G4-G5, which is 42 wires.
- Each outgoing wire selects a local of its group, or an incoming wire on the
  same track. Straight through is always allowed. A turn is allowed onto a
  vertical output only for t < 1 and onto a horizontal one only for t ≥ 1, so
  no configuration closes a loop.
- Selector widths: sinks 12:1 to 27:1, wires 5:1 to 19:1. In total there are
  116 selectors, 531 configuration bits and about 43.5k µm² of interconnect
  (calibrated model, `area.py`).

`groups_rrg.GroupsRRG` builds the same graph from a list of groups:
2,252 edges and 42 wires, identical to the compiler's own `GroupRRG`.

### 1.2 Physical placement (GDS run 46367538911)

Synthesis flattens the design, so the placed instances have no hierarchical
names. `place_attr.py` labels instances in three ways:

- every configuration latch by its owner (track field: that group's wire
  selectors; sink field: that cell's sinks; tile field: the cell);
- every flop by its hierarchical net name;
- everything else by majority vote of its neighbours over modest-fanout
  nets.

This attributes 37k of the 99k instances. Centroids are in µm, with the die
1724 × 711:

```
+------------------------------------------------------------------------+
|                 [G4]L12                   T4       T8         T11      |   y ~ 600
|         [G1]                     L1                                    |
|    L3      I2  I9      [G2]  [G0]                                      |   y ~ 500
|                           [G5]    [G3]                T10              |
|                                              T14                       |
| SRAM0                                                          SRAM1   |
| .......                                              T13      .......  |   y ~ 300
| .......                                                       .......  |
| .......        RD/WR      sh7      sh5    sh0                 .......  |   y ~ 150
| .......                                                 C6    .......  |
| .......   WORDS                                               .......  |
+------------------------------------------------------------------------+
```

The placer ignores the logical grid, as nothing constrains it to it
(MESH_REGIONS is off):

- the three shifters (0, 5, 7) sit in a row near the stream reader/writer
  and the word network;
- the CRC (6) sits next to SRAM bank 1;
- the timers sit to the right;
- the logic cells, I/O and the switch selectors sit top-left/centre, near
  the 2,121-latch configuration store.

A group's members are 260-1,140 µm (Manhattan) from its selector logic:

| switch | members: distance to the switch's selector logic (µm) |
|---|---|
| G0 | sh0 785, L1 259, sh5 609, C6 1139 |
| G1 | I2 79, L3 166, sh7 795, T8 1051 |
| G2 | T4 504, I9 239 |
| G3 | T10 460, T11 791 |
| G4 | L12 45, T13 1138 |
| G5 | T14 518 |

**Consequence for the study.** A group decides which selectors exist and
how wide they are, not what lies next to what. Moving a group boundary in
the drawing moves no hardware, and making two cells "neighbours" in a group
does not shorten a wire. Variants are judged by:

- routability: the placer and router on the variant's own graph, and SAT for
  failures;
- selector width, configuration bits and area (model now; synthesis and GDS
  for a candidate);
- wire count.

Physical wire length shows up only in a GDS run.

## 2. Switch variants (compiler models)

| variant | groups | wires | widest sink | cfg bits | interconnect area (model) |
|---|---|---|---|---|---|
| **A3H** (baseline) | 2 x 2 blocks | 42 | 27:1 | 531 | 43.5k |
| **corner** | G0 = {0,1,5,6}, G3' = {5,6,10,11}: 5 and 6 in both | 42 | 35:1 | +24 | +4.6k |
| **corner+v** | corner, plus T wires G0 <-> G3' | 48 | 41:1 | +54 | +8.6k |
| **row2 {12,13,14}** | G4 and G5 merged | 36 | 27:1 | -15 | +0.9k |
| **col4 {4,9,14}** | G5 merged into G2 | 36 | 27:1 | -8 | +0.7k |
| **A3H T=4** | 2 x 2, 4 wires each way | 56 | 30:1 | +72 | +7.0k |
| **io1 1-9** | A3H, the I/O cell and logic cell 1 swap grid places | 42 | 27:1 | -4 | -0.7k |
| **io1 1-2** | A3H, the I/O cell and logic cell 1 swap with cell 2 | 42 | 27:1 | 0 | +0.1k |

All eight are free of structural loops (`GroupsRRG.loop_free`: no cycle among
the wire selectors under any configuration).

- **Corner adjacency.** In the corner variant G0 and G3' have no wires of
  their own: no cell of one neighbours a cell only in the other. Cells 5
  and 6 bridge them, because every sink of 5 and 6 selects from both
  switches' locals and incoming wires. G3' gains wires to G1 (6 -> 7 west)
  and keeps G4.
- **Corner encoding.** A 35:1 or 41:1 sink exceeds the RTL's 5-bit sink
  field, so cells 5 and 6 need 6-bit sink selectors (an encoding change).
- **Relabels (io1).** An I/O tile selects any of the eight pins through its
  own configuration, and the placer ignores the logical grid (1.2). So
  which grid place is the I/O cell is only a choice of which switch it hangs
  off: a `KINDS`/`LOGIC` parameter change with no other hardware.

### 2.1 Routability (heuristic placer + PathFinder, up to 400 placements)

Three workloads, each run on each variant's own graph:

- the 29 chip programs;
- held-out family 3: two or three serial/SPI parts in one program. Seed 11
  gives the 90 of 300 that fit A3H's PEs, and seed 12 gives 210 of 1,000.

| variant | chip programs | family 3, seed 11 | family 3, seed 12 | placements tried, mean / max (seed 12) | wires, mean (seed 12) |
|---|---|---|---|---|---|
| A3H | 28/29 | 89/90 | 199/210 | 4.0 / 74 | 8.2 |
| corner | 29/29 | 90/90 | 210/210 | 1.5 / 3 | 6.1 |
| corner+v | 29/29 | 90/90 | 210/210 | 1.0 / 1 | 4.5 |
| row2 {12,13,14} | 29/29 | 89/90 | 199/210 | 5.7 / 84 | 8.4 |
| **col4 {4,9,14}** | **29/29** | **90/90** | **210/210** | 3.3 / 47 | 8.6 |
| A3H T=4 | 29/29 | 90/90 | 210/210 | 1.1 / 2 | 7.6 |
| io1 1-9 | 28/29 | 90/90 | 210/210 | 14.7 / 35 | 6.6 |
| io1 1-2 | 26/29 | 90/90 | 210/210 | 15.2 / 35 | 8.2 |

**A3H's chip-program miss is heuristic.** A3H's `i2c_target_rw` needs more
than 400 placements here; the real build routes it at placement 529.

**io1 1-9 really loses `i2c_target_rw`.** The full compiler search (1,600
placements, both lowering modes) does not route it. io1 1-2 also loses
`i2c_target` and `i2c_uart_tx`.

**Every A3H failure in family 3 is a three-UART-receiver program.** There
are 12 (1 + 11), and row2 fails the same 12. They are measured limits, not
search misses:

- the full compiler search (1,600 placements, both lowering modes) routes
  none of them;
- the exact router (SAT, `switch_study/exact.py`, K = 10, `exact_check.py`)
  finds no routing on A3H's 10 best placements for any of them. This is
  bounded, not a proof over every placement.

On col4, the exact router routes all 12, each at its second placement. That
same cell assignment does not route on A3H, so the gain comes from the
topology, not from a luckier placement search.

### 2.2 Why A3H fails three receivers

The three shifters sit at cells 0, 5 (both in G0) and 7 (G1). With three
receivers, two of them are in G0, and on every one of the 10 best placements
G0 needs exactly 6 incoming nets (each receiver's `rx`, `rx_fall` and timer
tick), against 6 incoming wires (3 from G1, 3 from G3).

The receive inputs come from the I/O cells 2 (G1) and 9 (G2), both east of
G0. The wires from G3 cannot carry them, because of the anti-loop turn rule:

- a wire turns onto a vertical output only on track 0, and onto a
  horizontal one only on tracks 1-2, keeping its track;
- the detour from the east into G0 through the bottom row (down, west, then
  up into G0) turns onto a horizontal on track 1 or 2, then onto a vertical
  on track 0, which is impossible.

So everything from the east enters G0 over the three G1 -> G0 wires, and two
receivers need four. G3's wires into G0 can carry only G3's own locals (the
timers 10 and 11).

**col4** puts cell 14 in I/O cell 9's group, which gives that group a wire
west along the bottom row (14 -> 13). Cell 9's input then reaches G0 with one
turn (west, west, then north on track 0). **row2** merges 12-14 instead, so
cell 9 still has to go down first, and it fails exactly like A3H. **corner**
gives cells 5 and 6 the bottom switch's wires as well, which doubles their
inflow. **io1** moves an I/O cell into G0, which removes the need for the
inflow.

### 2.3 Overlapping switches: two tiers, and every 2 x 2 window

The groups need not partition the cells. Two layouts pull the bottom row's
switches up a row, so that row 2 never has a switch of its own:

```
 tiered (6 switches)                    windows (8 switches, one per 2 x 2 window)
  U0={0,1,5,6} U1={2,3,7,8} U2={4,9}     W0={0,1,5,6}   W1={1,2,6,7}   W2={2,3,7,8}   W3={3,4,8,9}
  D0={5,6,10,11} D1={7,8,12,13} D2={9,14} W4={5,6,10,11} W5={6,7,11,12} W6={7,8,12,13} W7={8,9,13,14}
```

In both layouts a cell under several switches selects from all of them.
Neighbouring switches that share cells need no wires between them: the
shared cells bridge them. Wires join only the switches that do not overlap:
in windows, those two columns apart, all running east-west. So no wire ever
turns, and the turn rule that blocks A3H never applies.

| variant | chip programs | seed 11 | seed 12 | placements tried, max | wires, mean | widest sink | cfg bits | area (model) |
|---|---|---|---|---|---|---|---|---|
| tiered, T = 3 | 29/29 | 90/90 | 210/210 | 18 | 4.5 | 50:1 | +82 | +15.1k |
| tiered, T = 2 | 28/29 (`usb`) | | 210/210 | 33 | 4.5 | 42:1 | +6 | +5.9k |
| **windows, T = 2** | **29/29** | **90/90** | **210/210** | **4** | **2.5 / 3.5 / 4.4** | 54:1 | +58 | +16.9k |
| windows, T = 3 | 29/29 | 90/90 | 210/210 | 4 | 2.5 / 3.5 / 4.4 | 62:1 | +138 | +26.5k |
| windows, T = 1 | 23/29 | 43/90 | 64/210 | | | 46:1 | -66 | +5.0k |

**Windows at T = 2 route everything, almost always at the first placement.**
Routes are short: most nets stay inside one window, since any two cells
within a 2 x 2 window share a switch. T = 3 adds nothing measurable. T = 1
is too few wires: the full-duplex serial parts need more than one wire
between windows.

**The cost is in the sinks.** An interior cell sits under up to four
windows, so its sinks see 54 entries and need 6-bit selectors. The wire
selectors are few (32 wires, 5 bits each).

### 2.4 Recommendation (switches)

**windows, T = 2** is the strongest measured layout:

- every chip program and all 300 combinations route, almost always at the
  first placement (A3H needs up to 529);
- routes average 2.5-4.4 wires, against 5.7-8.2 on A3H;
- it costs +58 configuration bits and about +17k µm² of selectors in the
  model, roughly 3% of the standard cells.

**col4** is the cheapest change that routes everything measured (+0.7k µm²),
but its margin is thin.

**RTL.**

- `experiment/switch-windows`: `mesh.v` GROUP=2 (overlapping groups from
  `GCELLS`). Wire selectors live after the word network, and sinks are 5 or
  6 bits per cell. `fabric_overlap.py` holds the same encoding text and an
  independent decoder; its graph is edge-for-edge the study model (3,492
  edges). `mesh_3x5_A3H_win` compiles and checks all 29 chip programs.
- `experiment/switch-col4`: `mesh.v` GMAP. A3H's images are byte-identical.

## 3. Word network: one reader/writer pair per bank

### 3.1 Today

- One stream reader and one writer, each able to address either bank
  (address bit 10).
- Each single-port bank round-robins its three clients (host, reader,
  writer).
- In the mesh, one receive shifter (`rx_cell`) and one transmit shifter
  (`tx_cell`) reach the word network. Every other shifter has a one-byte
  holding register (transmit) and receive register, paced by the host.
- The lowering gives the reader to a `via` argument first, then program
  order, and the same for the writer.

### 3.2 Demand (held-out family 3, `streams_demand.py`)

Each part's byte period comes from its line rate: a serial part takes
bit × (start + data + parity + stop) clocks per byte, SPI takes 16 × half.
A host-paced stream fails when its byte period is shorter than the host's
time per byte. That host time is about 9 link strobes to poll and write
(transmit) or about 6 (receive), at several clocks per strobe through the
synchronizers.

Of 200 sampled combinations, 69 fit A3H's PEs (the rest: shifters 4-5 > 3,
or a compiler gap in SPI-in-combination, `unknown signal open`):

| host time per byte | 1 reader + 1 writer (A3H) | 2 readers + 2 writers |
|---|---|---|
| any host: combinations needing a host-paced stream | 54 / 69 | 1 / 69 |
| fast host (80 clocks) | 69 run | 69 run |
| MCU host (400 clocks) | **34 run** | **69 run** |
| bit-banged host (2,000 clocks) | **15 run** | **68 run** |

### 3.3 The prototype (RTL `experiment/bank-streams`, contract `mesh_3x5_A3H_s2`)

**Ports.** A second stream reader and writer (`mesh_soc` STREAMS2) sit
beside the first. Every stream addresses either bank by its address bit 10,
as today. Each single-port bank round-robins five clients: host, reader,
writer, reader 2 and writer 2.

This differs from the brief's "one pair per bank". Pinning pair *b* to bank
*b* would keep each arbiter at three clients and shorten the wires to the
macros, but a region would then stay inside one bank. The generalised
arbiter (`grid_stream_bank` NC) keeps today's cross-bank regions, and the
compiler can still put each pair's regions in one bank. If the GDS run
shows the five-way muxes or the wires across the die costing more than they
should, the per-bank restriction is the next step.

**Worst-case service latency.**

- At most 4 denials before a grant: the round-robin bound, proven by
  `arbiter_bound5_tb`, which also checks that a lone request is granted at
  once.
- The grant is followed by data 2 clocks later, through the SRAM pin flops.
- So a request reaches its FIFO within about 7 clocks.

**Credits and FIFO depth.** These are as before: 2 credits per reader and a
2-entry FIFO per writer. That sustains 2 bytes per 7 clocks per stream,
against the fastest part's 1 byte per 32 clocks (SPI at half 2).

**Host contention.** The host is one of five clients per bank. It waits at
most 4 clocks and never starves a stream; the existing contention benches
pass unchanged with NC = 3.

**Overflow.** As before:

- the writer's ready drops when its FIFO or region is full;
- the shifter holds one byte in its receive register;
- a further byte is dropped and sets `rx_over`.

With at most about 7 clocks of service against at least 32 between bytes,
only a full region overflows.

**Mesh side.**

- A second receive cell and a second transmit cell: word-network bits
  120:117 and 124:121, stored only with STREAMS2, 15 for none.
- They connect straight through, rx -> writer 2 and reader 2 -> tx, with no
  word processing (CRC, compare, gate, escape stay on the first pair).
- Host registers 0x40-0x4E hold base, length, start, status and count for
  the second pair.

**Compiler.**

- `fabric_lower` gives the second transmit stream and the second receive
  stream to the second pair. Function arguments and results stay on the
  first pair.
- `fabric_map` encodes the two cells, and only for a STREAMS2 contract: A3H's
  images are unchanged.
- `fabric_build` names the ports `reader2` and `writer2`.

**Tests.** `programs/streams_rx2.spt` (two receives and a transmit, all at
3.125 Mbaud) and `programs/streams_tx2.spt` (a receive and two transmits)
compile on both contracts:

- On s2 every stream runs from or into SRAM.
- On A3H the second receive stream lands in a host receive register, and
  the second transmit goes through a holding register.

Both programs pass at the mesh's pins on s2.

## 4. Status (physical)

Each prototype is an RTL branch from A3H (blank-fill 3bfb547, GDS run
46420406322 is the baseline), with its chip pin tests:

| branch | contract | pin tests | CI test | GDS |
|---|---|---|---|---|
| experiment/bank-streams 7953728 | mesh_3x5_A3H_s2 | streams_rx2, streams_tx2 pass; A3H overruns streams_rx2 | pass | 7953728 failed at 7 min (memory inside the STREAMS2 generate: no macro found); 7a20eff routed clean (DRT 0, KLayout DRC 0, LVS 0) but failed timing: hold -0.136 ns at bank row2_col2's SRAM pin flops, setup -0.725 ns CRC 6 -> shifter 7 |
| experiment/switch-windows 143742a | mesh_3x5_A3H_win | 31 programs incl. combo_srx23_srx64_srx37 | pass | stuck: yosys interpreted the GROUP=2 constant functions for hours (tile experiment too). Fixed in e5595a7 (tables built once: elaboration 3m00 vs A3H 2m32); tile experiment passes, gds running |
| experiment/switch-col4 d1007ee | mesh_3x5_A3H_col4 | 31 programs incl. two three-receiver combos | running | running |

Physical comparison against A3H (GDS run 46420406322, final/metrics.json);
prototype columns are filled when their reruns finish:

| metric | A3H 46420406322 | s2 (gds 46527758518, failed) | windows (gds 46542967265, failed) | col4 (gds 46544962472, passed) | windows-hold 84eab6e (gds 46616551682, passed) | windows-edge 4e46b44 (gds 46652730724, passed) |
|---|---|---|---|---|---|---|
| stdcell area (µm²) | 500,609 | 525,878 (+5.0%) | 520,339 (+3.9%) |  498,173 (-0.5%) | 523,082 (+4.5%) | 523,184 (+4.5%) |
| utilization | 49.6% | 51.7% | 51.2% |  49.4% | 51.5% | 51.5% |
| setup WS (ns) | +1.006 | **-0.725** (5 paths: CRC cell 6 `additive` -> shifter cell 7 `skip_left`/`crc_bit`; one o21ai_1 at 2.1 ns slew, a repair miss) | +0.150 |  -0.755 slow (signoff warning; every col4 program >= +2.47 in per-program STA) | +0.244 slow (typ +6.29; 0 violations at every corner) | -0.821 slow (signoff warning: 15 paths from one cl[12] logic-table config flop; typ +6.86; every program >= +1.40 in per-program STA) |
| hold WS (ns) | +0.263 | **-0.136** fast corner (11 paths: bank row2_col2 pin flops -> SRAM A_REN/A_MEN/A_WEN/A_ADDR) | **-0.162** fast corner (13 paths, same bank row2_col2 pin flops) |  +0.234 | **+0.208** fast corner (0 violations at every corner); SRAM inputs +1.330 fast / +3.367 slow | +0.256 fast (0 violations at every corner); SRAM inputs +1.272 fast / +3.311 slow |
| DRT first-pass violations | 22,072 | 23,071 (final 0) | 25,759 (final 0) |  21,808 (final 0) | 26,490 (final 0; the local replay's trajectory exactly) | 24,440 (final 0; the local full flow's trajectory exactly) |
| routed wirelength (µm) | 1,903,206 | 2,010,244 (+5.6%) | 2,077,064 (+9.1%) |  1,960,297 (+3.0%) | 2,117,079 (+11.2%) | 2,051,197 (+7.8%) |
| route DRC / KLayout DRC / LVS | 0 / 0 / 0 | 0 / 0 / 0 (Magic: 46 illegal overlaps) | 0 / 0 / 0 (Magic: 44) |  0 / 0 / 0 (Magic: 44) | 0 / 0 / 0 (Magic: 44) | 0 / 0 / 0 (Magic: 48) |
| antenna violating nets | 1 | 1 | 0 |  1 | 1 | 1 |

Signoff fails on setup only at the typical corner (slow-corner setup is a
warning) and on hold at every corner.

Later runs (2026-12-01): SRAMs at the core edges with a kept A_CLK buffer
on window switches (4e98590, gds 46565805887) routed worse: 159 routing
DRC, 58 KLayout DRC, 13 LVS (shorts around both macros), setup -1.255; that
layout predated the pin columns (windows-edge below). The window switches at A3H's placement
failed only SRAM-input hold (worst -0.162 ns: the macro's 0.594 ns library
hold + 0.25 ns uncertainty + 0.161 ns clock skew, against the resizer's
three delay gates). experiment/windows-hold (e0d92d7) puts eight kept delay
gates on every SRAM input; on 46542967265's routed design with the
resizer's 146 cells replaced by the chain, local STA gives SRAM-input hold
+0.781 fast / +2.658 slow, setup >= 13.8 ns. Its GDS (46580430142) fixed
hold (+0.209) but failed routing: 506 DRT, all around row2_col2, because
global placement spread the 336 chain gates over a millimetre and their
nets ran across the macro. 84eab6e places each input as a column under its
pin in signal order (flop, g[0] .. g[7], pin) and marks the cells FIRM
before detailed placement (Project.FirmManualPlacements). A local replay of
the CI flow (steps 35-49, same container) routed it with 0 violations
before the push; CI (gds 46616551682) then repeated the local DRT
trajectory exactly and passed every check: hold +0.208 fast (SRAM inputs
+1.330), setup +0.244 slow, 0 violations at every corner. Per-program
STA (tools/sta/sweep.sh mesh_3x5_A3H_win, 31 programs): every program
setup >= +3.19 slow (usb_device), hold >= +0.208 fast, actor outputs >=
+4.56 (usb_device_in). Window switches
cost +4.5% stdcell area and +11.2% wirelength over A3H.

experiment/windows-edge (4e46b44) puts the windows-hold design's SRAMs at
the core edges again (x = 2.88 and 1574.4, A_CLK through a kept buffer),
now with the signal-order FIRM pin columns. A full local LibreLane flow
(Slurm, 20 min) routed it with 0 violations before the push; CI (gds
46652730724) repeated the local DRT trajectory exactly (24440 14050 12825
459 7 0 | 1025 140 88 0) and passed: hold +0.256 fast (SRAM inputs
+1.272), DRC/KLayout/LVS 0, antenna 1. Same stdcell area and utilization
as windows-hold; wirelength 3.1% lower (+7.8% over A3H). Slow-corner setup
is -0.821 (warning; typ +6.86): every violator starts at one logic-table
configuration flop of cl[12], which configuration-aware STA treats as
static. Per-program STA (31 programs): setup >= +1.40 slow (usb_device,
usb_device_in), hold >= +0.256 fast, actor outputs >= +3.34
(usb_device_in). The gds job took 2h55, every step about 25% slower than
windows-hold's (detailed routing 1h56 vs 1h35 with fewer violations), a
slower runner.
