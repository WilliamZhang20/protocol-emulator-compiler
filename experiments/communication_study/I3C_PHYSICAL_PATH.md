# I3C generalization and physical closure: investigation and next experiments

Baseline: window RTL commit bdd424dde7c6d70a184ca34e2ab159cef56c3ee0, GDS
run 46838147219. Ongoing I3C edits in both working trees are uncommitted and
are not represented by this GDS. Read them as a prototype, not a measured
physical result. No files belonging to that work were changed here.

## Existing building blocks and gaps

| Need | Already in window RTL | Question or actual limitation |
|---|---|---|
| Event sequencing and delay | IO tile generates registered qualified edges/levels; timer starts/stops/counts and generates ticks; logic tile has a four-state controller; shifter has routed start/shift/sample/abort inputs. | Measure composed edge-to-pin latency and state/event timing, including IBI/Hot Join. Uncommitted `word_network.v` hardcodes FC/07/FD, eight identity bytes and turn/restart controls: useful experiment, but makes protocol state and constants part of shared memory routing. Compare a generic event-gated word capture/compare and local sequencer/counter against it before retaining that interface. |
| Pad ownership | IO cell exposes dynamically routed value and output enable; static configuration selects open-drain or push-pull. | Static `fa[4]`/`fb[4]` cannot independently choose mode at runtime. Explore a local mode/drive-enable signal or two safe local drive paths; establish break-before-make, release and mutual-exclusion contracts. The top currently ORs I/O-cell outputs, so multi-cell assignment to one pad needs a defined rule. |
| Sampling/edges | IO can emit rising and falling edge events; shifter has separate shift and sample inputs and 1–16 bit internal frame length. | Measure synchronization and event pipeline latency and whether pulses can keep pace. Two event outputs are not automatically an I3C DDR implementation. Stream transfers are bytes; >8-bit frames require explicit packing/transfer verification. |
| Framing and queues | Shifter has pre/post fields, 1–16 bit frame, parity, coding, CRC link; existing memory streams transfer bytes. | Test T-bit ownership and timing, multi-byte framing, parity validation, buffering/backpressure and corrupt-frame behavior. Compare reusing framing and local control with dedicated extra datapath. |

The existing `examples/fabric/i3c_sdr_target.spt` states it keeps SDA open
drain and does not implement HDR-DDR, IBI or Hot Join. Its source test uses
half=40 at a 50 MHz fabric clock, i.e. 625 kHz SCL. The separate peer's own
comments say it omits T-bit timing, HDR and multi-target arbitration; its
testbench instantiates only a clock, not the chip. Neither is a proof of I3C
compliance, full-speed operation or physical pad timing. Choose an exact I3C
Basic version and target operating mode before specifying acceptance tests.

## Physical measurements from bdd424d

Flat GDS and precheck pass, but manufacturability report reports 2 antenna
nets. 519,833 µm² standard cells, 98,839 µm² SRAM macros, utilization 51.2%,
slow setup +0.748 ns, fast hold +0.253 ns, detailed route DRC 0, KLayout DRC
0, LVS 0. Slow-corner max-slew has 18 pin violations in two nets:

* `_06413_`, source `_35108_/Y`, 2.696 ns vs 2.507 ns, 9 violating pins.
* `_23780_`, source `_29600_/Y`, 2.542 ns vs 2.507 ns, 9 violating pins.
  This net lies on the reported worst slow-corner path from the CRC tile's
  `additive` register to `uio_out[0]`. Do not assume it is a configuration-only
  or harmless path without configuration-specific proof.

The report lists 138 max-fanout pin violations; 136 are clock-tree leaves,
worst 18 sinks against a reported limit 8; two are signal drivers: `_52107_/Q`
(shifter parameter address bit, 9) and `fanout3922/X` (configuration data,
9). Four antenna diodes appear as connected loads on the latter, so first
verify the check's fanout counting and its limit versus clock-tree constraints;
do not automatically treat clock leaf counts as functional fanout problems
or waive them. The SDC sets design max fanout 10, while the report says 8;
resolve the applicable library/port rule and any tool counting convention.

After detailed routing, Metal3 antenna nets are `net271`, SRAM bank1 input
flop D, ratio 321.54 vs 200, and `net4309`, inverter `_26016_/A`, ratio
268.18 vs 200. The latter already has `ANTENNA_74` on the routed net. Global
repair had reached zero before detailed routing. Check repair protection and
diode effectiveness at those exact gates in the final extracted layout; try
local diode/metal jumper placement, then reroute and recheck DRC, hold and
setup. Never just remove the report or disable the checker.

Risk regions: SRAM edge/pin columns and hold chains (fixed placement and short
hold slack), long horizontal Metal3 channels across macros, the CRC/word-port
to pad path, wide shared selector/configuration/reset nets, and clock-tree
leaves. Reports establish hazards, not a new congestion heatmap; generate one
from global-route per-layer overflow and final routed DEF before claiming a
specific bin is currently congested.

## Other agent's locality candidate

`ARCH_POLISH.md` reports anneal0's 239/239 mappings, 2.09 to 1.39 mean grid
steps, and 12 to 215 cases within one window, on a corpus of 29 chip examples
and 210 synthetic combinations. These are mapper results, not measured wire
length on an anneal0 hard-macro chip. The flat anneal0 layout routed but its
slow-corner setup worsened (-1.056 ns vs -0.613 ns in that comparison).
Earlier 1,000-case capacity data included 593 compiler lowering failures;
repair and resample first. Include single-protocol functional stress, I3C,
USB and Ethernet, not only parallel unrelated protocol combinations.

Hard macros might enforce geometry, but `HARD_MACROS.md` is a plan, not proof:
the tile RTL exists but no tile or full array is yet hardened. Existing sizing
estimates place a shifter near 83% of its proposed slot; proposed local enabled
flops instead of configuration latches could add ~38k µm² chip-wide. These are
estimates. A macro also creates boundaries and pin-access/channel/clock/PDN
constraints. The shared window switches and word network remain outside the
tiles, so cross-tile routing does not disappear. A timer-to-shifter link is an
optional measured shortcut, not a replacement for general routing.

The raw global-route database identifies 70 over-capacity cells: 11 on Metal2,
57 on Metal3 and 2 on Metal4. Every such cell is in the left (x < 155 µm) or
right (x > 1570 µm) SRAM-edge strip. The router's directional overflow report
has total 88 (17/69/2 respectively); the gcell summary is not the same counting
method. Detailed routing reports zero final DRC. Reproduce the per-cell
extraction with `extract_congestion.tcl`; `physical-bdd424d-overflow.csv` and
`physical-bdd424d.json` contain the extracted baseline. The library confirms
`default_max_fanout: 8`, explaining the stricter limit than SDC's 10.
The two slow driver cells lie at (357.12, 498.96) µm and (616.32, 491.40)
µm; their loads span x=152.64–432.48 µm and x=599.04–952.32 µm respectively.
The violating bank-1 SRAM-input flop is at (1668.96, 41.58) µm; the other
antenna sink inverter is at (481.44, 325.08) µm. These are coordinates on the
specific bdd424d layout; net names and positions will change after rerouting.

Repair replays are staged under `/scratch/wzhang20/eda/physical_bdd` on the
archived bdd424d design. Separate configurations test baseline replay,
antenna margin 30% and three detailed repair iterations, post-GRT slew margin
50% / max wire 250 µm, and clock-tree sink cluster size 6. All are experiments,
not approved fixes; they must be checked after routing and STA.

## Next sequence and gates

1. Preserve bdd424d run and create reproducible scripts/reports listing all
   final slew, fanout, antenna and per-layer congestion. Independently verify
   max-fanout rule and map affected drivers to netlist and coordinates.
2. On isolated physical branches, test targeted slew buffering/cloning, clock
   tree fanout controls, and antenna diode/jumper repair. Measure area, clock
   skew, all-corner setup/hold, final routed antenna and DRC/LVS; repairs can
   make timing or congestion worse. Establish zero or explicitly justified
   violations rather than silently relying on CI success.
3. In parallel with the existing I3C effort, create a feature-by-feature
   test matrix on a frozen revision: event-to-pin turnaround cycle sweeps;
   static/dynamic pad modes and contention; rising/falling sampling and width;
   frame/parity/T-bit/error handling; changing address and arbitration.
   Distinguish the peer-only model, actual mesh pins and full-chip external
   pins. State exact clock/rate and include pad/board limits.
4. Propose two minimal, general candidate interfaces for dynamic word capture
   and pad turnaround; evaluate unit/formal safety, pin tests and incremental
   synthesis before running full layouts. Coordinate with the active I3C
   work rather than changing its files. Keep baseline tests passing.
5. Redraw the corrected workload corpus and compare current arrangement,
   anneal0-LR, and 4-shifter candidates; recompile, pin-test and include word
   network/pad reachability, protocol timing, routing, SRAM access and I3C.
   A timer swap also needs timer-demand and power/clock-tree checks.
6. Harden one shifter and one logic tile as an experiment, with extracted
   timing, configuration-clock modeling, pin locations, PDN and area. Check
   layer use, pin access and congestion under the actual top-level stack.
   No full macro array until these tiles and their boundaries pass.
7. Compare flat baseline and candidate tiled layout in the same physical flow;
   retain only configurations that meet functional tests, full corner timing,
   antenna, DRC/LVS and a documented congestion/margin budget. Then combine
   the chosen I3C and stream changes and rerun, since individual wins do not
   guarantee combined closure.
