# Fabric compiler and architecture studies

The Python mapper consumes verified CIRCT operations through a native bridge.
`circt/` contains the C++ CIRCT dialect; older experiments
are under `../experiments/legacy_circt/`.

```text
.spt -> Rust parser -> verified CIRCT source IR -> lowering/frontend.py + logic.py -> tile graph
      -> mapping/router.py (place, route, emit, check) -> configuration + test plan
                     ^
     hardware/targets.py -> architecture.py / group.py / overlap.py
                     ^
          experiments/arch_study / switch_study / heldout
```

- **Language lowering:** `lowering/frontend.py` converts the frontend model into
  tile operations and host plans; `lowering/logic.py` packs logic. Helper functions are expanded by CIRCT
  (`backend/circt/helper_expansion.h`) before lowering. Python still performs latency
  balancing and needs smaller pass boundaries.
- **Hardware models:** `hardware/architecture.py` defines contracts, register
  encoding, grid and the original routing/check model. `hardware/targets.py`
  defines only the current window ASIC; the experimental catalog is in `../experiments/arch_study/target_catalog.py`. `hardware/group.py` and
  `hardware/overlap.py` describe switch routing and decoding.
  `src/hardware/window_geometry.rs` is the first Rust migration: `spatial model-overlap
  CONTRACT.json` builds the overlapping-switch selector geometry;
  `test_overlap_rust.py` compares it with the Python reference. The active
  mapper still uses Python geometry, routing and emission.
- **Mapping:** `mapping/router.py` places, routes, emits and checks. It does not
  parse source. `build.py` joins frontend, lowering, mapping and outputs.
- **Shared corpus:** `fabric_corpus.py` defines regression workload sets used
  by tests and studies; studies should not import test files for these sets.
- **Studies:** `../experiments/arch_study/`, `switch_study/` and `heldout/` use the same
  target and mapper models. Some construct additional experimental graphs;
  their results are not an RTL implementation or physical signoff by themselves.
- **CIRCT dialect:** `circt/` contains the shared C++ dialect and verifier.
  `frontend_tool.cpp` verifies and exports source IR without the historical mapper.
  `source_operations.h` and `legacy_operations.h` separate source operations from
  old-chip experiments. `../experiments/legacy_circt/map.cpp` is a historical
  experimental driver; the production
  window mapper has not yet been ported to C++/CIRCT.
- **Historical lab:** `../experiments/legacy_circt/` contains older CIRCT, lane and grid experiments.
  It is not the backend; the historical RTL it targets is not the window ASIC.

The CLI targets `mesh_3x5_A3H_win` (registered actors and overlapping
windows), with the exact RTL revision pinned in `src/backend/window.rs`. Other
contracts are available to studies. From a checkout, run
`python3 backend/build.py mesh_3x5_A3H_win examples/uart.spt /tmp/uart`.

`test_fabric_map.py` checks the mapper; `test_fabric_lower.py` checks source
lowering and regression coverage. With `RTL_ROOT` it also compares applicable
committed hardware configuration images. See each study's README for its own
measurement assumptions and commands.

## C++/CIRCT migration

The Rust geometry model is checked against the Python reference; it is a model,
not the production mapper. `model-overlap` currently covers only overlapping-switch
geometry and selector ordering; it does not place, route, encode or validate a
configuration, and it does not replace Python in `spatial build`.

Next port the window routing-resource graph and configuration decoder to C++/CIRCT,
then port placement, routing and lowering as separate passes. For each migration compare
across named targets, rejected inputs, exact selector/configuration encodings,
and source-to-pin tests before removing the corresponding Python path. Keep
an independent hardware/configuration checker; two copies of the same bug are
not evidence of correctness. Existing studies and the installed CLI must keep
working at every step.

The Rust frontend can also emit the expanded source as registered CIRCT MLIR:
`spatial frontend-mlir examples/i2c.spt --inline-helpers`.
`test_circt_frontend.py` verifies and round-trips this IR through the CIRCT
dialect. Source machines have a structured operation with ordered states and
transitions; transition expressions are structured MLIR attributes. Set
`SPATIAL_CIRCT_LIB` to the built shared library to visit verified source IR
from Python without JSON transport. This is the frontend
boundary only; it is not a CIRCT backend.

The CIRCT `window_topology` operation verifies the window contract geometry; it does not yet implement tile semantics, mapping or bitstream generation.
