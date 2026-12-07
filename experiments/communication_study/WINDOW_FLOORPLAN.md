# Window-switch floorplan investigation (bdd424d)

Reference: window-switch GDS run 46838147219, commit bdd424d. Coordinates in
µm, origin bottom left. The two SRAM macros are fixed at x≈2.9 and 1574.4,
y≈81; each is about 147×336. The previous placement census estimates PE
centers by grouping named connected standard-cell instances. It does not find
every cell belonging to a tile and is not a macro bounding box. Flattened
logic, buffers and switches overlap; moving an estimated center does not move
the corresponding whole logical block.

## Candidate A: preserve current logical cell order

An initial geometric test area between SRAM inner keepouts is roughly
x=153–1571 and y=0–703. Five columns and three rows give nominal centers
x={294,578,862,1146,1430}, y={586,352,118}, top to bottom. This is an
accounting sketch, not a legal floorplan: routing channels, power, pin shapes,
shared switches, word links, configuration buses and the SRAM pin strips
still need area. In particular, the most constrained layer is Metal3 near
the SRAM edges. Equal slots do not mean all types are equally dense.

```
              logical positions represented physically (proposal only)
           col0      col1      col2      col3      col4
 top       SH0       LG1       IO2       LG3       TC4
 middle    SH5       CRC6      SH7       TC8       IO9
 bottom    TC10      TC11      LG12      TC13      TC14
         left SRAM   <----  switches + shared routing  ---->   right SRAM
```

The largest estimated center moves are IO9 (+1138 x, -243 y), TC10 (-1076 x,
-36 y), SH5 (-611 x,+204 y), IO2 (+580 x,+40 y), and LG12 (-250 x,-409 y).
This mechanically preserves the current logical mapping but sends IO9 far
from the chip's top-left pin region. It is a baseline for physical
feasibility, not a claim that the current logical ordering is best.

## Candidate B: locality-oriented reorder

The existing `experiments/arch_study/ARCH_POLISH.md` proposes this resource
ordering (requires a new matching chip/compiler target):

```
           IO        TC        TC        TC        TC
           SH        SH        CRC       LG        LG
           TC        IO        SH        TC        LG
```

Its 239/239 corpus mappings and lower grid-distance score are logical mapper
results. The flat-placer trial routed but had worse setup (-1.056 ns versus
-0.613 ns in that comparison), and 593 of 1,000 held-out cases were affected
by a compiler bug. Re-run an independently checked, single-protocol-focused
corpus before treating this as the winning ordering. I/O placement, word
links, the CRC/shifter direct link, switch access, and the combined I3C changes
must be evaluated. Do not compare that older -0.613 ns timing with bdd424d's
+0.748 ns as if both were the same baseline.

## How to move it without assuming success

1. Update cell attribution to recognize `fabric.fabric.cells[N]` and measure
   physical center, spread, configuration and switch/word ownership, pin
   access and top-layer congestion from bdd424d. Retain the actual routed
   baseline. A 70-gcell overflow map, concentrated at SRAM edges, is already
   `physical-bdd424d-overflow.csv`; global overflow is not final DRC.
2. Experiment on a copied, clean revision: try large soft regions / placement
   hints for neighboring functional groups and measure whether locality
   improves without harming routing. Existing hard-fence experiments failed;
   earlier ownership had a labeling bug, so report which plugin/version was
   used and do not claim all placement constraints are impossible. Soft
   regions do not guarantee a strict geometric grid.
3. In parallel, harden one shifter and one logic tile using the RTL boundaries
   in `HARD_MACROS.md`. Measure their legal width/height, occupied metals,
   edge pin access, routing and full clock/configuration timing models. Compare
   retaining latch generated-clock semantics against enabled flops; do not
   silently pay the estimated ~38k µm² flop conversion cost.
4. Model the complete grid before hardening 15 blocks: two SRAMs, macro halos,
   switch and word-network positions, regional configuration distribution,
   top routing/power layers and channels. Test both A and B, including the
   actual I/O and SRAM pin coordinates and physical pin counts. Preserve the
   general switch connections; adjacency is not an implicit private lane.
5. Assemble and route a small neighboring tile pair plus its real switch
   connections, then a full 3×5 top. Compare extracted setup/hold, slew,
   antenna, per-layer overflow, wire length, DRC/LVS and area against the same
   bdd424d reference; re-run the protocol tests. Advance only if this physical
   structure actually meets the electrical and routing gates.
