# Next experiments: close architecture evidence gaps

The current evidence supports a direction, but not a release decision. Keep
protocol capability generic in hardware: the compiler places stateful PEs and
routes their data/control on the fabric; do not add an I3C-only datapath. Keep
compiler coverage, pin behavior, and physical signoff as separate evidence.

## Status and next experiment

| Question | Evidence already measured | Missing evidence | Next experiment / acceptance |
|---|---|---|---|
| Which resource mix helps held-out workloads? | Candidate 4 maps 379/1,030 (30/30 singles); 3x6/17 maps 753; 3x6/18 maps 911; fifth-shifter trade maps 493. The regression-derived screen v0 now maps 33/34 on candidate 4 and 34/34 on the ABI-correct 3x6, including all 30 standalone programs and four generated concurrent mixes. Its sole candidate-4 refusal needs 6 timers and 7 merged timer/counters vs 5 available. See `PRODUCT_SCREEN_V0.md` and `product_screen_v0.json`. | A product-approved, weighted workload contract; physical RTL implementation. | Weight named workloads from actual supported pin tests and explicitly required concurrency/rates/service assumptions; add real streams and protocol combinations, then rerun mapping and record per-workload resource and route reasons. Preserve generic timer, shifter, IO, logic and capture resources; no protocol-specific cell. |
| Does 3x6 fit area and routing? | Candidate-4-native 3x6 synthesis maps to 460,919.8188 µm² (+12.43% vs matched candidate-4 3x5; SRAM blackboxed). Completed 3x6+FIFO job 3008422: final stdcell area 604,651 µm² (+11.3% vs matched 3x5+FIFO), GRT overflow 40 (M2 7, M3 28, M4 5), detailed-route wire 2,218,712 µm and 331,783 vias. Slow setup WNS is −1.605 ns with 43 violations; fast hold +0.214 ns with zero violations; fanout 157, slew/cap zero, antenna 3. Routed DRC, KLayout DRC and LVS are zero, but Magic DRC is skipped, PDN has 834 findings and 22 overlaps have disabled gates. Its final instance utilization is 58.23% of the fixed 1,208,170 µm² core; matched 3x5+FIFO final stdcell area is 543,366 µm², GRT overflow 28, wire 2,756,253 µm and 282,174 vias. | Completed 3x6 no-FIFO job 3008462: final stdcell area 601,786 µm² (+11.9% vs matched 3x5 no-FIFO), GRT overflow 22 (M2 4, M3 16, M4 2), wire 3,032,352 µm, 319,512 vias. Matched 3x5 no-FIFO is 537,736 µm², overflow 13, wire 2,741,522 µm, vias 282,027. No-FIFO slow setup WNS −2.070 ns/51 violations, fanout 153, slow slew 9, antenna 4; routed/KLayout DRC and LVS zero, PDN 834 and overlaps 22 with gates disabled, Magic DRC skipped. Its final instance utilization is 57.99% of the same fixed core. Both 3x6 variants fit the fixed floorplan geometry but fail timing and routing objectives and retain unresolved physical exceptions. No product-approved minimum area margin is specified, so the measured area increase is a Pareto cost, not evidence of exceeding an approved area limit. | Original 3x6+FIFO full-rule Magic `3008919` completed: 116,195 raw markers, all centers within the two SRAM macro placement boxes; per-rule counts match standalone SRAM at 2x except 8/11 boundary-marker deltas. The no-FIFO scan `3008921` also completed: 116,190 markers, all centers in SRAM boxes, with +5/+9 boundary-rule deltas. CI-GDS Magic `3008922` completed: 116,191 markers, all centers in SRAM boxes, with +5/+10 deltas. ECO Magic `3008952` completed with 116,195 markers, also macro-localized. These are localization results, not clean reports or approved waivers. ECO route `3008924` clears antenna but retains setup −1.605 ns/43 violations, fanout 157, 22 overlap findings, skipped Magic DRC and unreported PDN count. CI workflow `47071355054` GDS and GL passed; precheck remains active. The measured 3x6 implementation is rejected for setup/routing and unresolved signoff; the area increase is recorded, but no approved area-margin threshold is frozen. |
| Is SRAM bandwidth, latency, or host drain the bottleneck? | Both RTL traces show zero SRAM waits/conflicts. On exact matched candidate-4 full-chip PNR A/B, FIFO improves slow setup slack +1.307 ns but adds +1.047% stdcell area, +15 GRT overflow units and +6 fanout violations. In a separate 3x6 pin-test A/B, FIFO and no-FIFO have identical outcomes: 32-byte fast-poll RX2/TX1 passes 2.500, 3.125 and 3.571 Mbaud and overruns at 4.167 Mbaud (earlier without FIFO). Rate is computed from the SPT `FAST` bit period and 50 MHz clock. The corrected four-point sweep is deterministic, not a maximum-rate characterization. FIFO also passes the finite 8-byte slow-service case. | Full phase/rate/length service envelope and product need for two-byte elasticity. SRAM has no measured contention case. | Do not change SRAM ports. Retain RX FIFO only if product bursts require its second byte or timing margin outweighs measured congestion/fanout cost; then combine it with physical repairs and rerun signoff. See the matched reports under RTL `experiments/physical_repair/candidate4_fifo_vs_nofifo_3007372_3007430/` and the 3x6 rate A/B under RTL `experiments/physical_repair/candidate4_3x6_mapped_20261203/rate_sweep_summary.md`. |
| Does generic capture/compare enable I3C-like expansion? | I3C image maps; generic capture RTL is present; current pin test returns only 5/8 ENTDAA identity bytes. | Correct open-drain ownership/turnaround, full ENTDAA, private transfer, gate-level test, rate. | Build a protocol-agnostic capability matrix: dynamic compare value, sampled-edge selection, capture word/byte framing, drive enable/turnaround, ACK/NACK and state/event control. Test at pins first with I2C regression and I3C ENTDAA + private read/write; run the same top-level-pin test at gates. Count no capability from mapping alone. |
| Is the final chip tapeout-ready? | Earlier candidate-4 run 47009651096 had routed/KLayout DRC 0 and LVS 0, but 144 max-fanout violations, one antenna, 81 GRT overflow, Magic DRC disabled and 971,490 suppressed PSM findings. Repaired CI `af68749` has checks/formal/docs/tests green; workflow 47071355054 GDS and GL jobs passed, Tiny Tapeout precheck is still active. Local CTS6 run 3007462 clears fanout/slew/cap but leaves 2 antenna violations, 15 overflow, 834 PDN findings and 22 overlaps under disabled gates. Full-rule Magic DRC `3008689` completed exit 0 on archived CTS6 GDS with 116,191 raw boxes; standalone SRAM DRC `3008790` found 58,088 boxes, and every full-chip marker center is inside one of the two SRAM macro placement rectangles. The checked-in `src/config.json` explicitly disables Magic DRC for the hardened SRAM LEF-abstract integration and keeps KLayout DRC enabled as physical DRC signoff; `macro/.../README.md` documents the known LEF OBS/GDS geometry difference. This is the project's Magic exception, not an independent pass or evidence of external foundry qualification. | Current CI precheck; macro-specific exception accurately recorded; all enabled manufacturability/electrical checks and an explained exception-free result for non-exempt physical checks. | Finish precheck; retain the documented macro-specific Magic policy and establish any required external qualification; run required checks with gates active and close all remaining antenna, route, PDN, overlap and other exceptions. Do not claim tapeout readiness from green CI while required checks are skipped or violations remain. |

The candidate-4 corpus failure breakdown is available in
`resource_scenario_results.json` (1,030 generated programs; resource-capacity
classification, not a product workload). Its 651 unmapped cases partition as:

| Shortage combination | Cases |
|---|---:|
| Timer/counter only | 374 |
| Timer/counter + IO | 158 |
| Shifter only | 50 |
| Shifter + timer/counter | 11 |
| Shifter + timer/counter + IO + logic | 58 |
| **Total** | **651** |

The per-axis counts overlap: timer/counter 601, IO 216, shifter 119, logic
58. The leading generic 3x6 ABI mix removes these capacity refusals for the
34-case exploratory screen and maps 911/1,030 corpus entries, but still has
119 resource refusals and has not completed pin or physical validation. A
  candidate-4-native 3x6 synthesis screen measures +12.43% standard-cell
  area. The completed 3x6 physical runs occupy 57.99–58.23% of the fixed
  core, so they fit its geometry; the project has not set a minimum area
  margin. Their measured no-go is timing/routing and unresolved signoff, not
  an established hard area-limit violation.

## Run order

1. Finish the active candidate-4 GDS/precheck/GL CI; use its measured area and
   routing reports as comparator, not the older baseline estimate.
2. Extend the measured two-byte RX FIFO result with a sustained rate/length
   sweep and full physical run. Change SRAM endpoints or the macro interface
   only for a workload with measured bandwidth/arbitration conflicts.
3. Implement only the best generic 3x6 fabric and best SRAM-service alternative
   in experimental RTL. Keep both independently switchable so area, timing,
   and routing deltas are attributable.
4. Run the product-weighted compiler and pin suite, then synthesis, floorplan,
   route, and full signoff on baseline, fabric-only, SRAM-only, and combined
   variants under identical constraints.
5. Select based on zero data loss and supported protocol behavior first,
   followed by area, timing, routing, power and physical exceptions. Preserve
   generated inputs, tool versions, reports and failed runs for each row.

## Current constraints

- The 1,000 held-out combinations are generated stress programs, not product
  protocol requirements. They guide capacity, not release coverage.
- The chip has four bidirectional pads and a host link that can itself
  bottleneck stream service. More PEs do not add pins or host bandwidth.
- A second SRAM endpoint does not create a second physical port. A bandwidth
  claim needs measured macro grants/bytes, or a changed bank/port architecture
  with post-route evidence.
- Candidate-4 physical CI and isolated `bdd424d` repair runs are different
  source revisions; do not combine their metrics as if they were one design.

## Experiment protocol and completion gates

Use one immutable source revision, PDK bundle, constraints, tool versions,
seed, and workload inputs for every A/B pair. Keep each architectural change
independently selectable. Record the input hash and revision beside every
result. A run is **measured** only when its intended stage completes; a
queued/running job or a flow that stopped before that stage is not a result.

| Experiment | Control and variant | Measurements to capture | Decision gate |
|---|---|---|---|
| Anneal0 / locality | Current candidate-4 placement vs anneal0-LR, same resource multiset and compiler | Per-workload map success/reason; PE-to-PE and window distance; synthesis area; placement timing; per-layer GRT overflow; full-route wire, DRC, antenna and all-corner STA | Adopt only if corpus coverage is unchanged, locality improves the targeted paths, and physical metrics improve without a new exception. Old flat/fenced anneal0 results are historical and do not satisfy this gate. |
| Generic capacity | Candidate-4 3x5 vs 3x6/17 vs 3x6/18; exact endpoint/config ABI for each | Product-suite and stress-corpus mapping; unmap reason and blocked demand; endpoint encodability; config bits/bytes; synthesis cell area; floorplan channel margin; per-layer congestion; routed signoff | First reject any mapping that is not representable in the published bitstream ABI. A 3x6 screen advances only if synthesis/floorplan leave routable channels; physical claim requires matched full route and enabled signoff checks. |
| Host RX service | Same RTL with default polling vs fast polling, then one-byte vs two-byte RX elasticity | Rate × payload length × phase × poll schedule; bytes received/lost; poll latency distribution; RX high-water; SRAM grants, waits and conflicts | Declare a supported service contract only over the tested envelope with zero loss. Keep FIFO only if a required burst/latency case benefits and its physical delta fits. |
| SRAM service | Existing endpoint arbitration vs bank-paired/shared extra endpoint, only after contention stimulus exists | Per-bank request/grant/wait cycles, sustained bytes/cycle, read/write latency, macro port constraints, queue depth, area, critical path and route | No SRAM architectural change on current zero-conflict traces. Require a reproducible contention workload and a measured throughput/latency win before paying area/routing cost. |
| Protocol-agnostic expansion | Current compare/capture/drive-control fabric vs independently enabled generic primitives; exercise I2C and I3C plus another open-drain/event protocol | Pin-level ownership/turnaround, sampled edge, byte/word framing, compare result, ACK/NACK/event sequence, rate and gate-level equivalence; config and area deltas | No protocol-named RTL datapath. Capability is claimed only for complete pin-level sequences in RTL and GL; compiler mapping alone is insufficient. |
| Physical repair | Candidate-4 baseline vs one repair axis at a time, then a combined candidate | Per-corner fanout/slew/cap and setup/hold, per-layer overflow, antenna, routed DRC, KLayout DRC, Magic DRC, LVS, PDN/IR, electrical/IO checks and every waiver | Tapeout readiness requires every required gate enabled, zero violations or explicitly approved limits, and no unexplained waiver. A green CI badge or zero routed DRC alone is not the gate. |

### Same-resource placement screen (2026-12-03)

Added `compare_candidate4_arrangements.py` and archived its output as
`candidate4_arrangement_geometry_screen.json`. It compares the selected
candidate-4 kind map (`crc6cand_4`) with its same-resource alternate
(`crc6cand_3`) using the cached 1,000 generated designs and fixed mesh-region
centre geometry. Both map 349/1,000 on that subset with the same 651
resource-capacity failures; existing full-corpus records show 379/1,030 for
both, including all 30 single programs. In the as-drawn orientation, the
selected map has 318 versus 326 mean Manhattan µm/link and 787 versus 950
mean shifter-to-stream-port µm; the selected map is also slightly closer to
the pad (1,229 vs 1,242 µm). With both axes mirrored, the alternate improves
the pad estimate to 971 vs 984 µm and stream estimate to 761 vs 924 µm, at
the cost of 326 vs 318 µm/link. With left-right mirror only, the selected map
has a 695 µm stream estimate versus 743 µm for the alternate, while the
alternate is closer to the pad (1,184 vs 1,216 µm). This is a placement
heuristic using historical region centres, not RTL PPA, OpenROAD placement,
route, or signoff. It narrows which candidate/orientation merits a physical
trial; it does not close the anneal0-LR question or justify changing the
active RTL map.

### Anneal0-LR resource-balanced compiler screen (2026-12-03)

Extended the same cached corpus screen to the historical Anneal0-LR arrangement
with one timer position changed to a shifter, preserving P10's 4-shifter,
5-timer, 2-IO, 3-logic, 1-CRC resource multiset. All six possible timer-to-
shifter swaps map the same 349/1,000 generated programs, with the same 651
resource failures. Cell 2 is the strongest locality compromise in this
screen:

```text
P10 current:       lg lg lg tc tc    Anneal0-LR tc2→sh: io tc sh tc tc
                   tc crc sh io sh                         sh sh crc lg lg
                   sh io tc sh tc                          tc io sh tc lg
```

The cell-2 variant maps all 30 named standalone workloads, as does P10. Both
map 3/4 exact `PRODUCT_SCREEN_V0` concurrent cases; both reject only
`combo_srx37_spi1h8_stx37` for the same resource-capacity reason. It therefore
preserves this exploratory suite's compiler coverage but does not add capacity.
Its 1,000-case mean PE-link distance is 1.297 grid steps and mean window
distance 0.066, versus P10's 1.225 and 0.000. The trade is endpoint locality:
as drawn, cell-2 Anneal0-LR estimates 344 µm/link, 719 µm IO-to-pad and 556 µm
stream-shifter-to-port, versus P10's 318, 1,229 and 787 µm. With top/bottom
mirror, those estimates are 344/669/642 µm versus P10's 318/997/1,016 µm.
This is a non-dominated compiler/geometry screen, not evidence of a physical
placement or routed win. The complete six-swap results and hashed inputs are
in [`candidate4_arrangement_geometry_screen.json`](candidate4_arrangement_geometry_screen.json);
the supplemental standalone and exact-concurrency mapping results and
toolchain hashes are recorded there as well. No Anneal0-LR RTL map has been
applied. Promote the cell-2 map to RTL/PNR only after the workload contract is
frozen and a matched physical trial can measure placement, channel capacity,
timing, congestion and signoff.

## Open work outside the architecture sweep

- **Anneal0 arrangement:** it was not applied to active RTL. The corrected
  compiler screen now has a same-resource cell-2 rebalanced candidate with
  unchanged exploratory workload mapping and better pad/stream distance but
  longer mean PE links. It needs a frozen workload contract and matched
  physical placement/route before changing the RTL kind table.
- **I3C:** generic compare/capture is in the candidate, but the pin test still
  returns 5/8 ENTDAA identity bytes. Assignment, private transfer, turnaround,
  drive ownership, and gate-level behavior remain open. Preserve separate
  peer-model, RTL-pin, and GL results.
- **Product suite:** the 1,030 generated cases are stress data, not the
  product contract. Freeze named supported protocols and concurrent streams,
  define rates/durations/host service, then publish the failure classification
  for those workloads independently of the stress corpus.
- **Compiler maintenance:** px8/legacy controller removal and `circt/lab`
  retirement are separate cleanup tasks; they do not close hardware coverage
  or physical signoff.
- **Current 3x6 RTL screen:** the isolated `GROUP=2` prototype's initial
  `chip-synth-check` reported 105 combinational loops. Inspection decoded its
  packed `GCELLS` parameter and found invalid cell IDs (including 29 and 30)
  instead of the intended ten windows. The parameter is corrected in the
  isolated RTL worktree. The corrected RTL passes both the structural
  `chip-synth-check` and `make synth-check`. An IHP liberty mapped-area run and
  the fresh ABI-compatible remap now complete: it maps 911/1,030, including
  all 30 singles, with 119 resource failures and zero routing failures. This
  remap places shifters at cells 8, 10, 13 and 14, within the four-bit
  word-network endpoint ABI. The IHP liberty area comparison against a matched
  3x5 `GROUP=2` RTL baseline is running; neither synthesis area nor mapping
  proves physical feasibility. A matched floorplan/route remains open, and
  this older prototype is not a candidate-4-native 3x6 implementation.

## Execution ledger (2026-12-02)

This ledger separates finished measurements from work that is merely queued or
proposed. A mapped program, a passing peer model, and a clean physical gate are
different evidence and must not be promoted into one another.

| Workstream | State | Evidence / blocker | Next concrete action and closure condition |
|---|---|---|---|
| Candidate-4 full-chip physical | GDS complete; signoff has open exceptions | CI `47009651096`: 81 GRT overflow, 144 max-fanout, one antenna; routed/KLayout DRC and LVS are zero. Magic DRC is disabled; PSM/overlap findings are waived. | Close precheck, correct stale gate-test source-table assertion, rerun GL; repair fanout/antenna/congestion and run all required manufacturing/electrical checks with zero unexplained waivers. Do not call tapeout-ready until every gate is enabled and clean. |
| Candidate-4 GDS CI precheck and GL | Precheck was still running at the last checked status; GL failed before pin tests | GL import failed on stale A3H held-cell expectations, not on an observed pin behavior. Corrected assertion is staged in isolated branch worktree; its full simulation commit hook was still running. | Wait for workflow terminal state, commit the test fix after its hook passes, then rerun the workflow. Record the actual final precheck and GL outcomes. |
| Generic resource demand | Census/classification complete for the generated corpus | 1,030 generated programs = 1,000 held-out combinations + 30 singles. Candidate 4 maps 379; 651 fail resource capacity (not 641), with overlapping shortages: timer 601, IO 216, shifter 119, logic 58. This is stress coverage, not 1,030 protocol standards. | Preserve the per-program failure JSON. Separately build a product-weighted suite from real supported pin tests and explicitly concurrent cases; publish mapped/unmapped reasons for that suite. |
| Expanded generic fabric | Compiler-only sweeps complete; RTL/PPA absent | 3x6/17 maps 753/1,030; 3x6/18 maps 911/1,030. Area estimates put gross utilization around 57–58%, but estimated shifter width nearly consumes the available SRAM-edge channel. | Implement the 18-active mix in isolated RTL only after the contract is frozen. Synthesis/floorplan are screening gates; full route and signoff are required before claiming fit. Keep baseline source and constraints identical for the comparison. |
| SRAM service / RX elasticity | Matched physical comparison complete | FIFO improves slow setup +1.307 ns for +1.047% stdcell area, +15 overflow units and +6 fanout violations; both physical variants still have waived/disabled signoff gates. Traffic shows bounded burst elasticity benefit, no proven higher sustained rate. | Sweep phase/rate/length under a declared host service contract. Do not redesign SRAM ports unless a workload produces measured bank wait/conflict or macro-throughput saturation. Decide FIFO from product burst requirements plus physical repair results. |
| Candidate-4 CTS fanout mitigation | Matched candidate-specific run `3007462` completed | Against no-FIFO control `3007430`, CTS cluster size 6 removes max-fanout violations (142→0) and keeps slew/cap at zero, with +0.052 ns slow setup and +0.218 ns fast hold. Cost: +1.31% area, GRT overflow 13→15, wire +0.31%, antenna 1→2. PDN 834 and overlaps 22 remain under disabled gates; Magic DRC skipped. | This is the strongest measured fanout repair, not signoff closure. Decide if 52 ps setup margin is acceptable; repair antenna and enable/dispose PDN, overlap, Magic and electrical gates before release. Archive: RTL `experiments/physical_repair/candidate4_cts6_3007462/`. |

## CI blockers diagnosed (2026-12-03)

- Candidate `checks` failed before running stream/memory tests because the
  Makefile created `build/verilator` but passed the nonexistent
  `build/verilator/stream` directory as Verilator's `--Mdir`. A candidate
  branch fix now creates every stream test Mdir; local `stream-test` and
  `memory-test` passed with a fresh build directory.
- Formal setup failed before proofs because OSS CAD Suite release
  `2026-12-03` has no `linux-x64` asset; `2026-12-02` does. The CI repair
  pins that available release. Candidate precommit simulation must finish and
  the repair branch must be pushed before CI reruns can verify these fixes.
| I3C / protocol-agnostic capability | Mapping and generic capture prototype exist; pin behavior incomplete | Current pin test captures only 5/8 ENTDAA identity bytes; private transfers, complete turnaround/framing and GL behavior are unverified. | Isolate ownership/turnaround, sampling edge, dynamic compare/capture, ACK and framing tests at top-level pins. Run existing I2C regression alongside I3C; then run the same pin suite at gates. Hardware additions remain generic. |
| `anneal0` arrangement | Corrected same-resource compiler screen complete; candidate `anneal0_lr_tc2_to_sh` maps the same 30 named workloads, 3/4 contract-screen concurrent cases, and 349/1,000 generated cases as P10 | Fixed-centre geometry improves IO/stream proximity but worsens mean PE link/window distance; no RTL, placement, timing or routed evidence yet. | After freezing workload weights and rates, implement only this leading rebalanced map in an isolated candidate and run matched placement/PNR. Promote only if required mapping is unchanged and physical locality improves without new timing, channel, congestion or signoff exceptions. |

### Controlled comparison matrix

Keep four independently switchable rows: (A) current candidate-4 baseline,
(B) generic fabric change only, (C) SRAM-service/FIFO change only, and (D) both
changes. Use the same source base, PDK, constraints, tool versions, floorplan
inputs, workload images and signoff gates. For every row retain compiler
coverage and exact failure reasons; synthesis cell/macro area; floorplan/core
utilization; per-layer global-route overflow and wire length; post-route
setup/hold at every corner; fanout/slew/cap; antenna; routed and KLayout DRC;
LVS; PDN/IR and manufacturing results; and every disabled check or waiver.
Rows B–D are experiments, not tapeout candidates, until they pass the same
physical and pin-level acceptance suite as A. A missing result is marked
unmeasured, never inferred from an area proxy or CI green status.

### No-FIFO 3x6 pin result (2026-12-03)

The matched no-FIFO 3x6 RTL run passed 29 functional images (27 regular
selections plus `memory_bandwidth_fast` and
`protocol_control_extended_actor_fast`). Of 34 compiled images, the only
failures are the known `streams_rx2_32_fast12` receive overrun and I3C ENTDAA.
The no-FIFO I3C test returns the same first five identity bytes and ACK pattern
as the FIFO variant, so generic fabric capacity and RX elasticity do not fix
that protocol behavior. Per-program logs and rate summary are archived in RTL
`experiments/physical_repair/candidate4_3x6_mapped_20261203/`.

## Decision experiments: executable backlog (2026-12-03)

This backlog separates work needed for the current fabric decision from the
other roadmap items. A live process is not a result: count a run only after
its named stage and reports complete.

| ID | Experiment / current state | Fixed inputs and comparison | Required outputs / closure |
|---|---|---|---|
| P0 | Candidate-4 CI GDS/precheck/GL — GDS and GL passed; standalone full-rule Magic completed; Tiny Tapeout precheck remains active | `af68749`, exact CI GDS SHA-256 `e9c1dc10bd602dc2585f5b211eda3be13f272fc38dc82c881d24d8696becd276`. Physical metrics: 89 GRT overflow, 3 antenna pins, 150 fanout violations, +1.201 ns slow setup, routed/KLayout DRC and LVS zero; 971,490 PDN findings and 44 overlaps with gates disabled; CI skipped Magic DRC. Standalone Magic job `3008922` completed exit 0 on the exact GDS: 116,191 raw markers, all centers in SRAM macro boxes, +5/+10 boundary-rule deltas against two standalone SRAM reports. This is localization evidence, not a clean DRC report. GL covers only `chip_compiled_programs`; I3C is not included. Archive and hashed classification: RTL `experiments/physical_repair/candidate4_ci_47071355054/`. | Record terminal precheck. GDS/GL passing and macro-localized Magic findings do not clear antenna, fanout, PDN, overlap, skipped-check exceptions, or external qualification. |
| P1 | Candidate-4-native 3x6 + FIFO — job `3008422` completed. Final stdcell area 604,651 µm²; GRT overflow 40; detailed route wire 2,218,712 µm / 331,783 vias; DRT, KLayout DRC and LVS zero. Slow setup WNS −1.605 ns / 43 violations; hold +0.214 ns / 0; fanout 157, antenna 3. PDN findings 834 and overlaps 22 have disabled gates; Magic DRC skipped. Final instance utilization is 58.23% of the fixed core. | Matched 3x5+FIFO control; exact config/source comparison verified (all 427 resolved keys equal; RTL manifests differ only in `tile_shifter.v` and run script). Archive: RTL `experiments/physical_repair/candidate4_3x6_fifo_3008422/`. ECO continuation `3008924` completed: antenna 0, route/KLayout DRC/LVS 0, but setup remains −1.60477 ns WNS / −39.8103 ns TNS with 43 violations; hold slack +0.21379 ns, no violations. Full-rule Magic `3008919` on original GDS and ECO Magic `3008952` each report 116,195 markers localized to SRAM macro boxes. CI-GDS Magic `3008922` reports 116,191 markers, and no-FIFO `3008921` reports 116,190; both have all centers within SRAM macro boxes. Hashed reports and dynamic classifications are in the RTL variant archives. These are localization results, not clean Magic reports or external qualification. | Close Tiny Tapeout precheck; then assess all-corner timing, routing, antenna, configured DRC/LVS, PDN, overlaps and gate statuses. The measured 3x6 variant fails timing/routing and signoff closure; the area increase is quantified, and no approved minimum area margin exists. |
| P2 | Candidate-4-native 3x6 no-FIFO physical — job `3008462` completed, exit 0 | Matched candidate-4 no-FIFO 3x5 control; same die/floorplan/PNR settings apart from RTL/interconnect | Final area 601,786 µm² (+11.9% vs 3x5), GRT overflow 22 (+9), wire +10.6%, vias +13.3%. Detailed-route DRC 0, KLayout DRC 0, LVS 0. Still fails physical objectives: slow setup WNS −2.070 ns/51 violations, 153 fanout violations, 9 slow slew violations, 4 antenna nets/pins. PDN has 834 findings with its gate off; 22 Magic overlaps with gate off; Magic DRC skipped. Full archive: RTL `experiments/physical_repair/candidate4_3x6_nofifo_3008462/`. |
| P3 | Product workload contract — exploratory v0 exists, product-approved suite does not | Start from the 30 established standalone regression programs. Label each required, optional or experimental. Add concurrent cases only with named programs/PEs, pad assignment, simultaneous duration, rate, host polling schedule and loss tolerance. | Check in a versioned workload manifest with image hashes and those fields. Keep the 1,030 generated corpus and four synthetic concurrency mixes as stress data, not product requirements. Map required rows on each fabric; classify refusal as capacity, routing, ABI, functional, pin or physical. Do not weight unspecified assumptions. |
| P4 | Generic resource trade — compiler-only candidate-4-nearby demand sweep added; 3x5 physical reallocation and ABI-correct 3x6 comparisons remain open | Same 15-PE capacity screen: logic→TC maps 438/1,030 (+59), logic→shifter 424 (+45); +1 TC maps 443 (+64) but needs a 16th PE; none clears the v0 concurrent case needing seven merged TC slots. | Freeze product workload first. Then implement the best relevant same-size mix in candidate-4 RTL and run matched compile/area/route/signoff; use 3x6/17 only if its extra capacity is required. Demand-only results are upper bounds, not placement, ABI or PPA evidence. |
| P5 | RX host-service envelope — initial host-start-delay slice measured for 3x5 FIFO; full FIFO/no-FIFO product envelope open | Top-level-pin sweep sets `HOST_RX_START_DELAY_CYCLES` to 0–140 in 20-cycle steps on two SPT images. At 50 MHz, `fast14` is 3.571 Mbaud and all eight delays pass; `fast12` is 4.167 Mbaud, delays 0–80 overrun and 100–140 pass. The 140-cycle delay exceeds one 120-cycle 8N1 byte interval for `fast12`. SRAM wait/conflict counts are zero on every point. Raw results: RTL `experiments/stream_service/phase_sweep/`. | Extend over required payload lengths, poll cadences, longer/back-to-back traffic and exact candidate-4 physical source; add matched no-FIFO delays and GL pin tests. Record offered/received/lost bytes, poll-latency distribution, RX high-water, service gap and SRAM grants/waits/conflicts. These 3x5 FIFO results show start-delay sensitivity, not a supported product rate. Keep FIFO only if required bursts need it and completed physical deltas fit. |
| P6a | Stream-endpoint placement — conditional on product need for concurrent direct SRAM streams; not an SRAM-bandwidth experiment | Current 2-RX/1-TX image maps one RX to SRAM writer and the other to a host-held shifter. Compare that with a second generic reader/writer pair, then a bank-paired allocation, on the same named stream workload and host service schedule. | Record endpoint/PE mapping, loss, host polls, bytes/cycle and per-bank grants/waits/conflicts. A second endpoint can bypass host-held staging or improve bank assignment; it does not raise a bank's one-request-per-cycle macro limit. Prior `STREAMS2` result is old group-switch RTL (+5% area, slow setup −0.725 ns, fast hold −0.136 ns) and is not candidate-4 fit evidence. Advance only if a required workload benefits, then measure candidate-4 RTL and full route. |
| P6b | SRAM bandwidth/arbitration/macro change — no change justified or scheduled | Current two-bank arbitration is the control. Change arbiter/port/bank structure only after a required workload shows nonzero waits/conflicts or sustained grant saturation; vary one macro/bank axis at a time. | Require reproducible contention in control and a throughput/latency win in variant, equivalent semantics, and area/timing/arbitration/macro-port legality/route evidence. Current traces have zero SRAM waits/conflict cycles, and the corrected 3x6 fast-poll sweep shows identical FIFO/no-FIFO outcomes at 2.500, 3.125 and 3.571 Mbaud, with both overrunning at 4.167 Mbaud. If a product workload still has no contention, close with “no demonstrated bandwidth benefit”; do not route a speculative bandwidth change. |
| P7 | Protocol-agnostic capability / I3C — function debug independent of resource fit | Hold fabric fixed. Test capture/compare, sample edge, drive enable/turnaround, byte framing and ACK/NACK/event sequencing at top-level pins; retain I2C regression as control. | Diagnose current 5/8 ENTDAA identity capture; then demonstrate full ENTDAA assignment and private write/read at RTL pins and GL pins. Report exact phases/rate and distinguish model, RTL and GL evidence. Any new RTL primitive must be reusable, not I3C-named, and separately area/mapping measured. |
| P8 | Anneal0/locality — not applied to active RTL | Corrected compiler: current arrangement vs anneal0-LR on the same required manifest, same resource multiset and route constraints | Compare mapping, communicating-PE distances, critical paths, placement/GRT/DRT and signoff. Promote to RTL only if mapping is unchanged and repeatable physical benefit appears without new exceptions. |
| P9 | Manufacturing/signoff closure — current candidate is not tapeout-ready | One frozen source/GDS with exact PDK/rule-deck versions; never mix candidate revisions | Resolve SRAM macro-internal Magic markers with IP/foundry evidence; enable applicable Magic/PDN/overlap/electrical checks; close antenna and overflow or record approved limits. Archive tool versions, reports and every exception. CI green is necessary, not sufficient. |
| P10 | Candidate-4 FIFO + CTS-6 PNR `3009363` completed exit 0 (2026-12-03 15:11 UTC); full-rule Magic retry `3010414` is active. | Final: route/KLayout DRC 0, LVS 0, slow setup +0.606 ns, fast hold +0.239 ns, zero setup/hold/slew/cap violations. Relative to FIFO/default CTS: +1.20% stdcell area and +0.42% route wire; fanout 148→1, antenna 2→1. Residuals: 834 PDN findings, 22 overlaps (`ERROR_ON_ILLEGAL_OVERLAPS=false`), one antenna and one fanout violation. Final GDS/hash and reports archived in RTL experiment folder. | Await Magic DRC and dynamic macro classification. This run does not clear CI candidate precheck or PDN/overlap/antenna/fanout exceptions. |
| P11 | Same-resource alternate (`crc6cand_3`) is executing stage 70 KLayout DRC after antenna-repaired detailed route; route DRC is 0 (2026-12-03 15:25 UTC). | Stage-64: area 541,996 µm² (−0.25% vs control), routed wire +0.87%, vias +0.41%, GRT overflow 35 vs 28. Slow setup −1.506 ns/28 violations; fast hold +0.253 ns/0; fanout145; antenna4 after 47 diodes. | Wait for KLayout/LVS/Magic terminal reports. The as-drawn alternate fails setup/antenna objectives; not historical `anneal0-LR`. |
| P12 | Same-size candidate-4+FIFO logic→timer/counter screen — DRT iteration 2 at 60% with 12,602 intermediate violations (2026-12-03 15:25 UTC); compiler census complete. | Maps 438/1,030 (+59); all 592 refusals resource-class. GRT area 524,576 vs 539,388 µm²; overflow 22 vs 28; wire −1.86%, vias −3.11%. Post-GRT setup/hold violation counts worsen. | Await final DRT, STA, antenna/fanout, KLayout DRC/LVS, PDN/overlap, Magic. Stress corpus is not product coverage or physical-fit proof. |

### Current stop/go decisions

- **SRAM:** do not change bandwidth yet. Existing traces show zero waits and
  conflicts. P5 must first establish saturation on a required workload;
  otherwise close P6 with a documented no-change decision.
- **Fabric:** do not select 3x6 as currently implemented. P2 is complete and
  shows the no-FIFO 3x6 row does not meet physical objectives despite clean
  routed/KLayout DRC and LVS: it has negative slow setup slack, fanout/slew,
  antenna, PDN and overlap exceptions, plus skipped Magic DRC. Compare the
  completed P1 FIFO row against matched controls; both 3x6 physical rows
  reject this topology as currently implemented. Original, ECO, no-FIFO and
  CI-GDS full-rule Magic scans have completed and place all marker centers
  within the SRAM boxes. The CI precheck remains active. Freeze required
  workloads before deciding whether to test a different resource mix or
  placement.
- **Resource mix:** a repeatable demand-only sweep now checks PE-count trades
  against the exact 1,030-program census. With one CRC PE reserved, the best
  tested capacity mix within 18 total PEs is the current 3x6 mix (4 shifters,
  7 timer/counters, 3 IO, 3 logic + CRC): 911/1,030. Same-size swaps to
  5 shifters map 732 if logic drops to 2, 803 if IO drops to 2, or 493 if
  timers drop to 6. A hypothetical extra shifter (19 PEs total) raises the
  capacity ceiling to 961; two more generic PEs in the 6/7/3/4 mix (21 total
  including CRC) reach 1,030. These are capacity-only results: the >18-PE
  cases exceed the current 3x6 slot budget, and none establishes ABI mapping,
  routability, area, or physical fit. The generator and exact output are
  `resource_mix_trade.py` and `resource_mix_trade_results.json`.
- **I3C:** do not count it as supported. Image mapping and generic capture do
  not establish ENTDAA or private-transfer pin behavior.
- **Other roadmap:** hard-macro/tile assembly, Qi, HDMI-CEC/SD coverage,
  px8/legacy removal, `circt/lab` retirement and KV260 board work are separate
  tasks. Track them in the project roadmap; they are not closed by this
  fabric/FIFO/SRAM experiment matrix.

### Physical update (2026-12-03 12:24 UTC)

The antenna ECO continuation `3008924` is now complete, exit 0. Its archived
variant is RTL `experiments/physical_repair/candidate4_3x6_fifo_antenna_eco_3008924/`.
It clears OpenROAD antenna (0 nets/pins), detailed-route DRC, KLayout DRC, LVS,
and hold, but slow setup remains −1.60477 ns WNS / −39.81028 ns TNS with 43
violations; max fanout remains 157 and 22 Magic overlaps remain. The flow
skipped Magic DRC and did not report a PDN violation count. Standalone
full-rule Magic job `3008952` on the ECO Magic GDS and `3008919` on the
original 3x6+FIFO GDS are active. No-FIFO and CI-GDS Magic jobs are pending;
CI Tiny Tapeout precheck remains active. The ECO removes antenna from the
exception list but does not close the timing or signoff gate.

### Physical update (2026-12-03 13:20 UTC)

Candidate-4 CI GDS Magic job `3008922` has completed exit 0 against the exact
archived CI GDS: 116,191 raw markers, all centers in the two SRAM macro boxes,
with +5/+10 per-rule boundary deltas versus two standalone SRAM reports. Its
report SHA-256 is `26435faf1175a9b5f9f7cc21407a43b8562df3b82487ddc0dc20dffd6b096d4b`.
The no-FIFO 3x6 Magic job `3008921` has also completed: 116,190 markers, all
centers in SRAM boxes, with +5/+9 per-rule boundary deltas; report SHA-256 is
`66a5345df78daab9019841e85ee7d0dda28ac3c8f9029da0eb3cbef232297d05`. Input
GDS hashes, report/placement/LEF hashes, invocation logs, and machine-readable
classifications are archived under their matching RTL variant folders.
These Magic results localize markers; they are not clean chip DRC results or
foundry waivers. CI Tiny Tapeout precheck `144229014356` remains in progress.

### Live status correction (2026-12-03 14:50 UTC)

The P12 compiler mapping census `3010067` was **not pending resources**: it failed
in 7 seconds because the CIRCT bridge could not load `libz3.so.4`. No mapped
coverage or resource-failure classification was produced. Fix the runtime
library path/container before resubmitting. P12 physical route `3009952` is
still running; its latest archived measurements are post-GRT stage 51 and do
not include final DRT/signoff. Candidate-4 CI `47071355054` has GDS and GL
success; precheck is still active. P10 `3009363` and P11 `3009745` are still in
DRT optimization; their dependent Magic scans remain queued. See RTL
`docs/next_Steps.md` for the cross-workstream reconciliation and experiment
gates.

**Runtime retry update (2026-12-03 14:53 UTC):** CIRCT bridge loading and a
UART frontend smoke check now pass inside the LibreLane container with isolated
Z3/C++ runtime libraries and a container-compatible loader for the Spatial
frontend. The exact P12 1,030-program placement/routing census was resubmitted
as job `3010135` and is running. No placement/routing classification exists
until its JSON report is written.

**Write-path correction (2026-12-03 14:57 UTC):** job `3010135` did execute
`arrange.evaluate` over the corpus but failed while writing its result into the
container's read-only checkout mount; that in-memory result was lost. The
mapping script now accepts `CANDIDATE4_MAPPING_OUT`, and retry job `3010176`
writes to `/scratch/wzhang20/eda/candidate4_logic_to_tc_cell1_mapping.json`.
Only archive a result after checking that file and its program/failure totals.

**P12 compiler census result (2026-12-03 14:59 UTC):** the corrected
GroupsRRG run maps 438/1,030 programs, exactly matching the capacity-only
estimate. Its 592 unmapped programs are all `resources` failures; no
placement/routing failures occurred. On this generated seed-13 corpus, moving
one logic PE to timer/counter capacity recovers 59 programs vs candidate 4's
379/1,030. The result is not product-weighted coverage or physical-fit
proof. Initial JSON and hash are archived in RTL
`experiments/physical_repair/candidate4_logic_to_tc_cell1_fifo/compiler/`.
Job `3010196` is regenerating the same census with exact shortage reasons for
each remaining resource-failure program.

**P12 exact residual shortage classification:** detailed census job `3010196`
completed successfully. It records all 592 failed program names and their
resource demands. Shortage incidences overlap (1,148 total): merged timer +
counter 7>6: 526; logic 3>2: 229; IO drivers 5>4: 216; shifters 5>4: 108;
logic 4>2: 58; shifters 6>4: 11. This same-size logic→timer/counter swap
trades the original third logic PE for a sixth timer/counter PE and creates
substantial logic pressure, yielding only +59 net mapped cases (438 vs 379).
Full per-program detail and checksum are in RTL
`experiments/physical_repair/candidate4_logic_to_tc_cell1_fifo/compiler/placement_routing_census_detailed.json`.
The candidate-4 baseline failure count on the 1,030 generated corpus is 651,
not 641; it is a program count with overlapping demand categories.

**Live PNR checkpoint (2026-12-03 15:02 UTC):** P10 `3009363` is at stage-64
IR-drop reporting but remains active; P11 `3009745` is at DRT iteration 1,
80%, 14,363 intermediate violations; P12 `3009952` is at DRT iteration 0,
10%, 22,633 intermediate violations. These are optimizer counts, not final
DRC or signoff. CI precheck is still running, and both dependent Magic scans
remain queued.

**P10 artifact checkpoint (2026-12-03 15:03 UTC):** job `3009363` reached
stage 65 (`magic-streamout`) and wrote a GDS in its run tree, but Slurm still
reports it active; downstream completion and its dependent Magic scan remain
open. P11 is still in DRT iteration 1 at 80%; P12 reached iteration 0 at 20%.

**Live PNR update (2026-12-03 15:05 UTC):** P10 `3009363` is running
KLayout DRC after Magic streamout/render and LEF generation; its DRC stage has
not emitted a result. P11 `3009745` DRT iteration 1 reached 90% with 14,363
intermediate violations. P12 `3009952` is at 30% of DRT iteration 0 with
20,093 intermediate violations. CI precheck is still active.

**Live PNR update (2026-12-03 15:06 UTC):** P10 `3009363` continues KLayout
DRC rule execution without a completed report. P11 `3009745` completed DRT
iteration 2 at 13,465 intermediate violations (M2 spacing 4,831; M3 spacing
83; M4 spacing 1; shorts 8,549 total; one off-grid) and began iteration 3.
P12 `3009952` reached 40% of DRT iteration 0 with 20,093 intermediate
violations. CI precheck remains active. These counts are not final DRC.

**Live status (2026-12-03 15:08 UTC):** candidate-4 CI precheck is still
active. P10 `3009363` is processing KLayout DRC rules. P11 `3009745` DRT
iteration 3 reached 30% with 10,459 intermediate violations, down from
13,465 at iteration 2 completion. P12 `3009952` is at 50% of DRT iteration 0
with 20,093 intermediate violations. Dependent Magic scans are queued; no
terminal route/signoff report is available.

**Live route update (2026-12-03 15:10 UTC):** P10 `3009363` continues KLayout
DRC rule execution. P11 `3009745` DRT iteration 3 reached 60% with 7,153
intermediate violations. P12 `3009952` DRT iteration 0 reached 60% with
17,636 intermediate violations. CI precheck remains active; these are not
terminal signoff results.

**P10 terminal PNR result (2026-12-03 15:11 UTC):** job `3009363` completed
exit 0. Detailed-route DRC, KLayout DRC and LVS are zero; slow setup slack
+0.606 ns, fast hold slack +0.239 ns; setup/hold/slew/cap violations zero.
Compared with matched FIFO/default CTS `3007372`, area is +1.20%, route wire
+0.42%, fanout violations improve 148→1 and antenna violations 2→1. One
antenna and one fanout violation, 834 PDN findings, and 22 overlaps remain;
overlap gate is disabled. Full GDS, metrics, and reports are archived in RTL
`experiments/physical_repair/candidate4_fifo_cts6_3009363/`. The standalone
full-rule Magic attempt `3009390` failed because `reports/` was absent; fixed
retry `3010414` is active. Candidate CI precheck remains active separately.

**P11/P12 route update (2026-12-03 15:16 UTC):** P11 `3009745`'s first DRT
route reached zero repair violations, then post-processing found 40 antenna
nets/pins and inserted 47 diodes; antenna-repaired detailed routing is now
underway. P12 `3009952` completed DRT iteration 1 at 13,013 intermediate
violations and began iteration 2. CI precheck remains active. P10 Magic retry
`3010414` is actively consuming CPU, but has not emitted its DRC report.

**P11/P12 route update (2026-12-03 15:20 UTC):** P11's antenna-repaired
reroute reached DRT iteration 1 at 30% with 1,180 intermediate violations;
the preceding route had zero repair DRC, then post-processing found 40
antenna nets/pins and inserted 47 diodes. P12 iteration 2 reached 30% with
12,716 violations. P10 Magic retry `3010414` is CPU-active at about 1.7 GB
RSS but has not emitted a report. CI precheck remains active.

**P11 route progress (2026-12-03 15:20 UTC):** the antenna-repaired DRT
reroute reached 60% of iteration 1 with 870 intermediate violations, down
from 1,180 at 30%. P12 remained at iteration 2, 30%, 12,716 violations at
this check. P10 full-rule Magic retry remains CPU-active at about 1.76 GB RSS
without a report. CI precheck remains active.

**P11 route progress (2026-12-03 15:21 UTC):** antenna-repaired DRT
iteration 1 reached 90%, with 548 intermediate violations, down from 870 at
60%. P12 remains at DRT iteration 2, 30%, with 12,716 intermediate
violations. P10 Magic retry `3010414` is CPU-active (~1.76 GB RSS) with no
report yet. Candidate-4 CI precheck remains active.

**P11 post-route STA update (2026-12-03 15:22 UTC):** `3009745` reached stage
64. Antenna-repaired route DRC is zero, but four antenna nets/pins remain after
47 diodes. Post-route slow setup is −1.506 ns WNS with 28 violations; fast hold
is +0.253 ns with zero violations; fanout violations are 145. GRT overflow is
35 vs 28 in the FIFO/default-CTS control. This placement fails current setup /
antenna goals; KLayout/LVS/Magic are outstanding. The dependent Magic script
now creates `reports/` before running.

P11 stage-64 area/routing data: 541,996 µm² stdcell area (−0.25% vs
543,366 µm² control), routed wire 2,089,077 µm (+0.87%), 290,096 vias
(+0.41%), and GRT overflow 35 vs 28. This modest area reduction does not
justify the −1.506 ns slow setup WNS, 28 setup violations, 145 fanout
violations, and four post-repair antenna violations.

**Live route/checkpoint update (2026-12-03 15:25 UTC):** P11 `3009745` is
executing stage 70 KLayout DRC after antenna-repaired routing; final route DRC
is zero, while stage-64 STA still fails setup and antenna limits. P12 `3009952`
DRT iteration 2 reached 60% with 12,602 intermediate violations. P10 Magic
retry `3010414` has no report yet; CI precheck remains active.

**Live physical refresh (2026-12-03 15:27 UTC):** CI precheck
`144229014356` remains in progress. P10 Magic `3010414`, P11 physical run
`3009745`, and P12 physical run `3009952` are confirmed active by Slurm;
P11's dependent Magic scan is still queued. P12 DRT iteration 2 advanced to
80% and 12,131 intermediate violations. P10 Magic has not emitted a report.
No route optimizer count is treated as a terminal DRC/signoff result.

**CI precheck completion (2026-12-03 15:28 UTC):** workflow `47071355054`
and Tiny Tapeout precheck job `144229014356` completed successfully. All nine
precheck checks passed; archived SG13CMOS5L DRC, zero-area, and pin-label XML
reports have zero items. The evidence is archived in the RTL repo under
`experiments/physical_repair/candidate4_ci_47071355054/precheck_reports/`.
This closes the precheck action only; antenna/fanout/PDN/Magic exceptions and
the P10/P11/P12 terminal results remain open.

**Physical advancement (2026-12-03 15:31 UTC):** P11 `3009745` now has a
zero-total KLayout DRC report and advanced to Magic Spice extraction. Its flow
and terminal checks remain open; full-rule Magic is still queued as dependent
job `3009747`. P12 `3009952` has started DRT iteration 3 without final route
DRC/STA yet. P10 standalone Magic `3010414` remains active and has emitted no
report. Treat P11's zero KLayout report as interim evidence only.

**P11 terminal PNR (2026-12-03 15:32 UTC):** job `3009745` completed with
exit 0. Final route DRC/KLayout DRC/LVS are 0, but slow setup is −1.506 ns
with 28 violations; GRT overflow 35 vs control 28; detailed wire +0.87%;
fanout 145; antenna 4 nets/pins after 47 diodes. Final stdcell area is
541,996 µm² vs 543,366 µm² control (−0.25%). This arrangement is a timing
no-go. Magic job `3009747` failed before running because the stock Tcl did not
create `STEP_DIR/reports`; retry `3010566` adds a Tcl wrapper that creates the
report directory. P10 Magic `3010414` and P12 physical `3009952` remain active.

**Live follow-up (2026-12-03 15:34 UTC):** P11 standalone Magic retry
`3010566` is running and has created its DRC report in the correct output
folder; its failed first attempt is closed. P10 Magic `3010414` remains active
with a zero-byte report. P12 `3009952` is in DRT iteration 3 at 50%, with 305
intermediate violations. The optimizer count is not final route DRC.

**P12 antenna-repaired reroute (2026-12-03 15:38 UTC):** first-pass DRT
reached one optimizer violation, then antenna analysis found 37 violations and
inserted 39 diodes. A new detailed-route pass is running after pin access; its
final DRC and post-route STA are not yet known. P10 and P11 standalone Magic
reports remain zero bytes while their scans run.

**Live check (2026-12-03 15:41 UTC):** P12's antenna-repaired reroute began
DRT iteration 0 and reached 20% with zero intermediate violations; final
routing/signoff is pending. P10 and P11 standalone Magic scans remain active
with increasing CPU and no report content emitted yet.

**Live check (2026-12-03 15:44 UTC):** P12 antenna-repaired DRT iteration 0
reached 40% at 844 intermediate violations; these fluctuate and are not final
DRC. Both standalone Magic jobs remain active with rising CPU and no report
content; keep them running.

**P12 post-route screen (2026-12-03 15:45 UTC):** antenna-repaired DRT has
zero detailed-route DRC, with 39 inserted diodes and one antenna net/pin still
remaining (from 37). Post-route slow setup is −0.995 ns with 19 violations;
fast hold is +0.259 ns with zero violations; fanout is 153. Final checkpoint
area is 529,921 µm² (−2.47% vs matched control), detailed wire/vias are
2,026,554 µm / 277,550 (−2.15% / −3.93%). Timing fails, so this same-size
mix is a physical no-go as built even though compiler mapping gains 59 corpus
programs. IR-drop reporting and downstream KLayout/LVS/terminal checks remain.

**P10 full-rule Magic closed (2026-12-03 15:50 UTC):** retry `3010414`
completed successfully on FIFO+CTS-6 GDS hash `57547d03...883959`. The report
contains 116,190 raw markers; all centers lie inside the two SRAM macro boxes
(58,097 / 58,093; zero outside or ambiguous). Against two standalone SRAM
reports the per-rule deltas are +5 N-well-spacing and +9 contact-overlap
boundary markers. This is macro-localization evidence, not a clean Magic result
or independent macro qualification. P11 Magic retry `3010566` and P12 physical
`3009952` remain active.

**P12 downstream status (2026-12-03 15:53 UTC):** IR-drop reporting completed,
and P12 has reached KLayout DRC after streamout/render. The KLayout job is
still active with memory/CPU use increasing; no final DRC/LVS result is
available. The measured post-route timing remains a fail (−0.995 ns, 19 slow
setup violations). P11 full-rule Magic retry `3010566` is also still active.

**P12 terminal PNR (2026-12-03 15:55 UTC):** physical job `3009952` completed
exit 0; detailed-route DRC/KLayout DRC/LVS are zero. One antenna net/pin
remains after 39 diodes, and fanout is 153. Slow setup is still −0.995 ns with
19 violations; fast hold is +0.259 ns with zero violations. Final area is
529,921 µm² (−2.47% vs control), detailed wire/vias are 2,026,554 µm /
277,550 (−2.15% / −3.93%). GRT overflow is 22 vs 28 control, wire/vias
2,705,083 µm / 273,405 vs 2,756,253 µm / 282,174. Added timer/counter
capacity buys 59 more stress-corpus mappings, and physical area/routing improve,
but timing fails; do not select this mix as built. Standalone Magic job
`3010779` is active; Magic was skipped by PNR config. PSM warnings/overlaps
remain, so this is not zero-exception signoff. P11 Magic retry `3010566` is
also active.

**Current physical run set (2026-12-03 15:59 UTC):** P10/P11/P12 PNR jobs
and candidate-4 CI/precheck are terminal. Candidate-4's precheck passed its
configured checks. P10 Magic and SRAM localization are complete; P11 Magic
retry `3010566` and P12 Magic `3010779` remain active. P11/P12 fail slow-corner
setup. P12 trades +59 corpus mappings for lower area and route usage, but still
has one antenna and 153 fanout violations. No zero-exception signoff claim is
supported.

**P11 full-rule Magic closed (2026-12-03 16:08 UTC):** retry `3010566`
completed successfully on exact GDS hash `6900e248...74e3ef7b`. The report has
116,192 raw markers; every center lies in the two SRAM macro boxes (58,097 /
58,095; zero outside/ambiguous). Per-rule deltas vs two standalone macro
reports are +6 N-well-spacing and +10 contact-overlap boundary markers. These
findings are macro-localized, not a clean Magic result or independent SRAM
qualification. P12 Magic `3010779` remains active.

**P12 full-rule Magic closed (2026-12-03 16:31 UTC):** job `3010779`
completed exit 0 on final GDS hash `469cce94...12a158f`. The report has
116,198 raw markers; all centers are inside the SRAM macro boxes (58,100 /
58,098, zero outside/ambiguous). Per-rule deltas against two standalone SRAM
reports are +7 N-well-spacing and +15 contact-overlap boundary markers. This
is macro-localization evidence, not a clean Magic result or independent SRAM
qualification. All PNR and standalone Magic jobs are now terminal; P12 remains
a timing no-go and no zero-exception signoff claim is supported.
