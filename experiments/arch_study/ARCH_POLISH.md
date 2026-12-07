# Architecture polish on the window-switch chip (2026-12-01)

Physical baseline: RTL `experiment/windows-edge` 4e46b44 (GDS 46652730724:
DRC/LVS 0, hold +0.256, slow setup -0.821 warning; contract
mesh_3x5_A3H_win, compiler variant `windows_T2`).

## 0. Tapeout readiness on windows-edge (RTL)

- [ ] slow-corner setup -0.821 ns: 15 paths cl[12] logic LUT register
      (`pool[8]` = q[2]) -> long track chain -> cl[5] shifter. No program
      configures it (per-program >= +1.40). Candidate: post-GRT timing repair
      (RUN_POST_GRT_RESIZER_TIMING 1, margin 1.5). Local flow reproduces CI's
      post-route STA exactly (RCX rules now in the local PDK).
- [x] antenna: 1 net 1.14x (every run has one). GRT_ANTENNA_REPAIR_MARGIN 30:
      local full flow 55 diodes + 29 jumpers, 0 antenna violations after
      routing, DRT 21603 12127 10610 330 0 | 1109 249 130 0.
- post-GRT timing repair at 1.5 ns found no setup violations (the global
  route estimate is ~2 ns optimistic on long mesh paths at the slow corner);
  routed slow setup only -0.821 -> -0.613. Next: 3 ns margins after CTS and
  after global routing (local run m3).
- [ ] precheck of 46652730724 (running).

## 1. Functional-locality and bottleneck census  (census.py, place_cells.py)

- [x] logical census, 29 programs + 210 held-out combos on windows_T2: all map.
- [x] demand: of 1000 held-out combos, 210 fit; 197 short of **shifters only**
      (4-5 > 3); 593 hit a compiler bug (below), not a resource limit.
- [x] physical placement of each cell on 46652730724 (place_cells.py).
- [x] join links with physical distance and the per-program critical paths.
- [x] write-up (below).

### Step 1 results

Logical grid (A3H kinds; windows overlap 2 x 2):

```
 0 sh   1 lg   2 io   3 lg   4 tc
 5 sh   6 crc* 7 sh   8 tc   9 io        * word port (memory)
10 tc  11 tc  12 lg  13 tc  14 tc
```

Where the placer put each cell (place_cells.py on 46652730724; die 1724 x 711,
SRAMs at the left and right edges):

```
|             2                                           4              |
|           3      9                        10                   8       |
|                                  1                                     |
|                                S(config store, 7.3k cells)             |
|                                                         13             |
|                                           12                           |
|                                                         11             |
|                       0        7       5          6       14           |
|    M(col0)                                              M(col2)        |
|           W(words)                                                     |
```

The placer sorts by kind: the three shifters in a row along the bottom (near
the stream reader/writer and word network), the timer/counters in the right
half, I/O and logic top-left beside the configuration store. The logical
grid's mixing does not survive placement.

Demand (239 programs: 29 chip programs + 210 held-out combos, all map on
windows_T2), logical links by kind pair, with physical centroid distance:

| pair | programs | links | window distance 0 / 1 | mean µm | max µm |
|---|---|---|---|---|---|
| shifter - timer/counter | 232 | 1,493 | 1,153 / 340 | 861 | 1,395 |
| io - shifter | 235 | 919 | 311 / 608 | 908 | 1,112 |
| io - timer/counter | 198 | 311 | 247 / 64 | 1,230 | 1,364 |
| io - logic (control) | 13 | 53 | 43 / 10 | 324 | 765 |
| logic - shifter | 12 | 39 | 31 / 8 | 707 | 1,106 |
| logic - timer/counter | 8 | 35 | 23 / 12 | 970 | 1,358 |
| logic - memory (word port) | 5 | 14 | 13 / 1 | 815 | 1,398 |
| timer - timer | 7 | 13 | 9 / 4 | 368 | 611 |
| CRC - anything | 2 | 11 | | 319-1,404 | |

Busiest cell pairs: 5-10 (sh-tc, 365 links, 482 µm), 2-7 (io-sh, 311, 914
µm), 2-5 (io-sh, 287, 1,112 µm), 0-2 (sh-io, 256, 716 µm), 0-8 (sh-tc, 232,
1,395 µm), 7-13 (sh-tc, 227, 911 µm). I/O cell 2 carries 871 of the
placements; I/O cell 9 only 81. Cells 4 and 14 (timers in the corners) are
almost unused (6 and 2).

Bottlenecks:
- **Shifters.** Of 1,000 held-out combinations, the only resource ever
  short is the shifter (197 need 4-5 > 3). Timers/counters (6), logic (3)
  and I/O never run out.
- **Compiler.** 593 of the 1,000 failed on `unknown signal open`: a lowering
  bug (static-control machines on an actor chip; connections naming a
  machine register were not rewritten to the actor output). The chip build
  hid it by retrying with LUT registers. Fixed (fabric_lower.py); the
  held-out sample is to be re-drawn with the fix.
- **Timing.** Every program's worst setup path (sta_wedge sweep, slow
  corner) ends at a shifter (cells 0/5/7, bottom row) and most start at
  I/O 2 or logic 3 (top-left), through switch selectors placed by the
  configuration store: usb_device / usb_device_in +1.40 (cl3 -> cl5),
  uart_pair_rx +2.39 (cl2 -> cl5), i2c_target_rw +2.52 (cl3 -> cl5). The
  structural worst (-0.821, unprogrammed) is cl12 -> cl5. The critical
  paths are the long functional links of the table.

Conclusion for step 2: the frequent relationships are shifter-timer,
io-shifter and io-timer, and the shifter is the scarce kind. An even
arrangement wants every shifter with a timer/counter and an I/O within
reach (a repeated sh + tc (+ io) motif), the spare corner timers turned into
shifters or spread, and the physical placement made to follow it (step 5);
otherwise the logical arrangement does not change wire length.

Compiler bug found: with static control on an actor chip, a connection that
names a machine register (`start: open`, `cs_n`) was never rewritten to the
actor output -> `unknown signal open`. The chip build hid it by retrying with
prefer_lut. Fixed in fabric_lower.machines_to_actors (alias rewrite),
uncommitted: test_fabric_lower.py then fails only on `stale spi.mesh_3x5_A3.hex` (SPI now
lowers to actors, not LUT registers). Land it with the compiler's move to the windows-edge
RTL: regenerate the images there and run the SPI programs at the pins.

## 2. Arrangement sweep (same resource counts, window switches)  (arrange.py)

Same resources as A3H (3 sh, 3 lg, 2 io, 6 tc, CRC = word port), same eight
window switches (T = 2); hard rule: a shifter west or east of the CRC.
`arrange.py search` anneals on a census-weighted proxy (each shifter its own
timer/counter, each shifter its nearest io, each io its nearest timer: grid
steps x link counts); many arrangements reach the floor (2,723, every pair
one step; A3H 4,793). `arrange.py map` runs the mapper on all 239 programs:

| arrangement | mapped | mean grid steps per link | mean window distance | programs needing no inter-window wire | placement tries |
|---|---|---|---|---|---|
| A3H | 239 | 2.09 | 0.37 | 12 | 1.02 |
| **anneal0** | **239** | **1.39** | 0.04 | 215 | 1.06 |
| anneal1 | 239 | 1.42 | 0.07 | 105 | 1.03 |
| motif (hand) | 238 (i2c_target_rw) | 1.37 | 0.02 | 226 | 1.01 |
| anneal2 / 3 | 238 (usb / i2c_target_rw) | 1.37 / 1.44 | 0.02 / 0.05 | | |
| anneal4 / 5 | 236 (i2c_target_rw, usb, usb_device) | 1.30 / 1.46 | 0.01 | | |

The arrangements that lose programs lose the control-heavy ones (logic
actors next to io, shifters and timers at once), which the proxy weighs
lightly: keep the full mapper as the judge.

### Corrected frontend and resource sweep (2026-12-02)

The older 239-program table above is a historical same-resource study; it
did not test the missing fourth shifter. After fixing `unknown signal open`,
I redrew 1,000 lowerable held-out combinations (seed 13, without requiring
them to fit A3H) and added the 29 single-program designs, including I3C.
Demand weights in this corpus are sh-tc 11,462, io-sh 5,568 and io-tc 3,165.
On the first 1,029-design corpus:

| arrangement | mapped | failures |
|---|---:|---|
| A3H | 304 | 725 resource |
| anneal0 | 304 | 725 resource |
| **sh4tc5_anneal0** | **375** | 651 resource, 3 routing |
| sh4tc5_anneal1 | 375 | 651 resource, 3 routing |

The updated corpus has 1,030 designs (1,000 held-out plus 30 singles,
including I3C). A3H and old anneal0 each map 305/1,030. Constraining the CRC
to cell 6 found two four-shifter candidates that map all 30 singles and
379/1,030 overall, with only 651 resource failures. The selected candidate
has lower mean grid distance (1.261 vs 1.292) and window distance (0.013 vs
0.014): `lg lg lg tc tc / tc crc sh io sh / sh io tc sh tc`. It places the
linked shifter at cell 7. The CRC tile comments in `tile_crc.v` require a
horizontal neighbor; `mesh.v` derives the actual east/west link from
adjacency. This map is applied in RTL and the `mesh_3x5_sh4tc5_win` compiler
target. All 32 images compile, and the main `chip_compiled_programs` pin
regression passes. The separate I3C ENTDAA pin test still stops after five
of its eight identity bytes; A3H's prior image has the same five-byte
failure. The I3C source now gates generic capture with its address state,
and the compiler resolves that FSM output as a directly placeable capture
source. I3C transfer completion remains in protocol coverage. Results and
candidates are saved in [arrange_map45_20261202.json](arrange_map45_20261202.json),
[arrange_search_4sh5tc_crc6_20261202.json](arrange_search_4sh5tc_crc6_20261202.json),
and [arrange_map45singles_crc6_20261202.json](arrange_map45singles_crc6_20261202.json).
The mapping metric is not physical signoff; the selected arrangement still
needs routed timing and DRC evaluation.

On the die (`arrange.physical`: region centres between the SRAMs, chip pins
all in the top-left strip x 30-191 µm, stream reader/writer bottom-left by
bank 0), best orientation of each:

| arrangement | mean link µm | io to pins µm | stream shifter to stream port µm |
|---|---|---|---|
| A3H in regions (as drawn) | 555 | 1,032 | 580 |
| A3H unconstrained (46652730724) | 861-1,230 on the top pairs | | |
| **anneal0 mirrored left-right** | **365** | **683** | **481** |
| anneal1 mirrored left-right | 374 | 665 | 479 |

```
anneal0, mirrored left-right (row 0 top; pins top-left; SRAM banks left and right)
  io  tc  tc  tc  tc
  sh  sh crc  lg  lg
  tc  io  sh  tc  lg
```

Memory: 406 of the 606 shifters in the 239 programs use a stream port, and
237 programs use the word network, so the shifters also want the stream
reader/writer (bottom-left): anneal0-LR puts two shifters beside it.

## 3. Targeted hardware changes (timer-shifter fast path, bank-local memory tile, control primitive gap)

- **Timer-shifter fast path.** A dedicated wire from each shifter's partner
  timer (nearest distinct) to its sinks. With the mapper unaware of it,
  partner links are 27% of the 1,493 shifter-timer links on A3H (23
  programs use only partner pairs) and **77% on anneal0 (132 programs)**:
  worth it only with a regular arrangement; then the mapper should prefer
  partners.
- **Bank-local memory tile.** Measured before (README section 3,
  bank-streams): a second reader/writer pair took MCU-host combinations
  from 34/69 to 69/69 at +5.0% stdcell; GDS passed on 650994b without
  windows. With the arrangement, each bank's reader/writer sits by its own
  shifters (anneal0-LR: two left by bank 0, one bottom-centre).
- **Control primitive gap.** The only hardware refusal on A3H is
  protocol_control_two_input: an actor transition on two inputs at once (a
  row tests one signal). A second event field per row (AND) would close it;
  no held-out family needed it yet.

## 5. Physical evaluation

- Experiment A (local, Slurm): windows-edge + MESH_REGIONS (A3H
  arrangement) + antenna margin + post-GRT repair.
- Experiment A (A3H + regions kept): DPL-0017 in post-GPL design repair.
- A2 (A3H + regions for global placement only, MESH_REGIONS_GPL_ONLY from
  the user's uncommitted plugin edit): global routing overflow GRT-0228.
- **Region labelling bug** (odb_mesh_regions.py): seed nets were not
  fanout-limited. Synthesis names broadcast nets after one member: the
  store's clear `store.by[110]...l.q.rn` (2,128 pins) and write data `.d`
  (278) seeded every latch they touch into cell 1 (88k um2 vs 18k for its
  peers), so column 1 was ~590 um wide. Fix: skip seed nets above
  max_fanout. Regions then balance (timers 18-19k, shifters/logic/CRC
  29-31k, io 8-10k um2; worst region 0.56 instead of 0.74). A and A2 ran
  with the bug.
- Experiment B: anneal0-LR (KINDS 370534740, WORD_PORT 7, LOGIC 17152 in
  project.v; the flow needs no compiled programs) + GPL-only regions, old
  labelling; B2 the same with the fix; A3 = A2 with the fix (control).
## 4. Spatial IR primitives (steer / gate / merge, as the switches implement them)
## 5. Physical evaluation of the best one or two layouts (+ region placement)

## Held-out protocols to add (user, 2026-12-01)

- [ ] Qi (WPC) backscatter: differential bi-phase decode
- [ ] HDMI-CEC: single open-drain wire, arbitration
- [ ] SD bus mode: CMD + DAT[3:0], CRC7 / CRC16

## Compiler cleanup (user, 2026-12-01)

- [ ] delete px8 and the legacy controller path that no longer targets a chip
      (px8 is reached from elaborate.rs/control.rs; test_plan goes through
      elaborate_for_plan, so cut carefully, gate on cargo test + fabric tests)
- [ ] circt/lab: tests the pre-mesh v2/grid fabrics at RTL b699bd5 (deleted
      from the RTL in 038593b) -> candidate for deletion with its CI job
