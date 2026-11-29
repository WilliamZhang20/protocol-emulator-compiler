# circt: the default compiler

`spatial check|build|run --test` run this flow (the CLI embeds these
modules; `src/fabric.rs`). It targets the actor chip `mesh_3x5_A3G`.

| Module | Role |
| --- | --- |
| `fabric_arch.py` | Contracts: cell kinds, register maps, switch encodings, latencies (`logic_meshes()`); the routing graph |
| `fabric_lower.py` | The frontend's IR (`spatial model-ir`) to actors: tiles, LUTs, control actors, host plans, pin-time corrections |
| `fabric_logic.py` | LUT truth tables and packing into logic tiles |
| `fabric_map.py` | Place (annealing), route (PathFinder), emit the configuration vector, check it with an independent decoder |
| `fabric_group.py` | Group switches (one per 2 x 2 group of cells): routing graph, encoding, decoder |
| `fabric_build.py` | One program end to end: `python3 fabric_build.py mesh_3x5_A3G prog.spt out/prog` |

Tests: `test_fabric_lower.py` checks that every program in the coverage
set compiles on every contract. With `RTL_ROOT` set, it also checks that the
RTL's committed images match. `test_fabric_map.py` covers the mapper.

Studies built on the flow:
- `heldout/`: the held-out protocol matrix. It generates protocols, runs
  them at the pins against spec-written peers, and classifies each gap.
- `switch_study/`: shared and group switches, with exact (SAT) routing
  bounds.

Experiments that are not this compiler live in `lab/`.
