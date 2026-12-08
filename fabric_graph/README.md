# fabric_graph: the interconnect as one graph

One routing-resource graph per fabric is the single source of truth for its
interconnect, after Canal (Melchert et al., "Canal: A Flexible Interconnect
Generator for CGRAs", IEEE CAL 2023, arXiv 2211.17207):

- **Nodes** are things that can be driven: PE locals, edge io events,
  constants, switch tracks, connection-block outputs, PE sinks.
- **Edges** are wires. A node with several incoming edges is a multiplexer.
  Each edge carries the selector field (bit offset, width in the
  configuration image) and the code that picks it, and optionally its delay
  (ns, per corner, measured from a real layout).

| File | What |
|---|---|
| `graph.py` | the IR: `Graph`, `Field`, `Edge`; `encode` (edges -> image), `resolve` (image -> what a node carries), acyclicity, `load_delays` |
| `switch_grid.py` | the 3 x 5 switch grid (RTL `src/mesh.v` `SWITCH_GRID`, contract `mesh_3x5_edgeio_d_sw`), and `anchor()`: each node's kept cell in the chip netlist |
| `exhaustive.py` | the exhaustive edge test: rounds that set every edge once, written as JSON for the RTL repo's `tools/sta/edges.sh` |
| `test_switch_grid.py` | graph consistency and round coverage |

## Consumers

- **RTL repo, exhaustive edge check.** `python3 -m fabric_graph.exhaustive
  OUT.json` writes the rounds. The RTL repo keeps a copy at
  `tools/sta/edges_sw.json` with the producing commit in its `source` field.
  Its `tools/sta/edges.sh` checks every edge in a GDS run by static timing.
  Each edge's selector is fixed by case analysis, and the path between the
  two nodes' kept cells must exist. The script also writes the per-edge delay
  table, `delays.json`. CI runs it in the gds workflow's `program_sta` job,
  after per-program configured STA.
- **Router.** `Graph.load_delays` attaches a `delays.json` corner, so a
  timing-driven router can route on slack (to do).
- **Translator.** The RTL repo's `experiments/switch_grid/translate.py`
  predates the graph. On all 82 translated programs (6,150 sinks), the graph
  resolves every sink exactly as the translator's check does.

## Checked so far

- The graph is acyclic: 249 nodes and 4,066 edges.
- Every edge encodes and resolves.
- 36 rounds cover the 3,880 non-constant edges exactly once.
- 36 edges into sinks that no tile reads have no cell, and are listed as
  `unanchored`: timers read sinks 0-2 of 6, CRC sinks 0-4.
