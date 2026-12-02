# Compiler stages and migration

The default hardware target is the overlapping-window ASIC pinned in
`src/backend/window.rs`. The current build remains a hybrid during migration:

```text
.spt
  -> Rust: parse, source diagnostics, emit source operations
  -> CIRCT: verify source operations, expand helpers, analyze protocol states and derive source connections
  -> Rust: source-level test plan (pins, peers, calls, timing, invariants)
  -> Python: protocol-to-fabric lowering and timing compensation
  -> Python: technology mapping, placement, routing, configuration emission
  -> Python: independently decode and check the emitted configuration
  -> host loads configuration; tests run on the pinned window ASIC RTL
```

A Rust exporter represents the frontend as registered
`spatial` MLIR operations. The default window compiler consumes those verified
operations through the native CIRCT bridge. The standalone
`backend/circt/frontend_tool.cpp` verifies this IR; it does not link the
old-chip mapper. Source data now uses structured MLIR attributes,
not JSON strings; most operations still use generic source dictionaries and
need stronger types and semantic verification. The reference
window geometry also has a Rust implementation (`spatial model-overlap`),
compared against Python; the active router still consumes the Python model.

The production exporter emits declarations, expressions, control bodies and
protocol tables directly from syntax without constructing the old Rust IR or
an in-memory JSON value. The old Rust logical model and its JSON export have
been removed.

## Source layout

- `src/frontend/`: Rust syntax, diagnostics, CIRCT emission and test plans.
- `src/backend/window.rs`: Rust adapter that invokes the current window compiler and its RTL runner.
- `src/hardware/`: Rust window-switch geometry model.
- `src/models/`: standalone analytical memory and stream models.
- `src/cli/`: project, simulator and terminal-interface support; `src/main.rs` defines the CLI.
- `backend/lowering/`, `backend/hardware/`, `backend/mapping/`: current Python window compiler stages.
- `backend/circt/`: C++ CIRCT source-IR verifier and window-topology operation; it does not yet map the window chip.
- `experiments/`: hardware studies and historical mapping experiments.

`src/lib.rs` is the Rust library entry point and exposes the frontend and analytical models; Cargo convention keeps `src/` as the crate root.

## Intended boundary

- **Rust frontend:** syntax, source spans/diagnostics, protocol semantics,
  helper expansion, host-facing APIs and the CLI. Produce a stable, typed
  source-level representation; never impose a placement.
- **C++ / MLIR / CIRCT backend:** lower source operations to typed protocol
  hardware operations (state, timing, bit/word streams, tile ports), select
  implementations, optimize and map the graph, place and route against a
  parameterized target description, then emit configuration and host interface.
  Placement and routing are backend work. Their algorithms should be measured,
  not assumed faster merely because they are C++.
- **Independent validation:** decode the emitted configuration against the
  hardware contract and exercise it on the real window RTL. Retain a checker
  independent of the emitter as Python is removed; do not simply translate the
  same bug into both paths.
- **Architecture studies:** consume the same target schema and mapping
  interfaces as production; experimental target definitions and evaluation
  scripts are separate from language lowering. A study model is not RTL proof.

The CIRCT `spatial.window_topology` operation verifies cell coverage, member indices, switch membership, track count and turn split for the window contract. It does not describe tile semantics, selector encodings, route legality or timing, and is not yet consumed by placement or routing.

The CIRCT bridge derives source connections from declarations and classifies
their referenced signals. The Python window mapper uses those references, but
does not consume the old lane target's input-check metadata. The CIRCT path
omits that metadata; it does not yet replace it with complete source type
checking or window-specific port verification. The legacy Rust JSON path still
reports the old checks for migration comparisons.

## C++ window mapper port

Keep the Python window implementation as the reference during the port. Build
C++ stages around explicit inputs and outputs: source IR and semantics; window
target description; lowered tile/dataflow graph; placement; routing; encoded
configuration and host interface; independent decode and validation. Do not
reuse the historical mapper's old-chip assumptions. Check each new stage against
window target fixtures, rejected cases and protocol execution at the pinned RTL
pins; a failed heuristic search is not proof of infeasibility. Switch the default
only after end-to-end parity and remove Python production code only when its
replacement is validated. Architecture studies may remain Python.

## Promotion gates

1. Replace generic source dictionaries with verified typed operations for
   events, control/state, streams, tile interfaces and timing.
2. Port one lowering pass at a time; compare source behavior, errors and
   emitted mappings against the reference, including edge timing and invalid
   programs. Preserve source spans and distinguish compiler gaps from physical
   resource limits and heuristic search failures.
3. Port window target models, placement, routing and emission; validate target
   topology and bit encoding against the RTL and independent decoder. Cover
   parameter changes, not only one 3x5 literal.
4. Run the protocol regression and held-out corpus at window RTL pins, plus
   relevant FPGA and physical timing checks. Publish explicit unsupported
   constructs and timing assumptions.
5. Only then make CIRCT the default backend and remove replaced Python. During
   the transition Python remains necessary and no full equivalence is claimed.

## Placement and routing strategies

The backend should support multiple **optional mapping strategies** against
one CIRCT hardware graph and target-resource contract:

- **Heuristic:** fast placement and negotiated routing; a time/search limit
  reports `not found`, never `impossible`.
- **SAT or SMT:** find a legal placement and routing, or prove infeasible only
  for the encoded scope. Include placement variables to claim infeasibility
  across placements; constrain switch-select conflicts, fanout, stateful
  resources, word paths and timing. Return a witness to the same independent
  configuration checker. A timeout is `unknown`.
- **MILP:** optimize legal mappings for stated objectives such as route length,
  register delay, timing margin and scarce resources. Report the objective,
  bound and optimality gap. Area and wirelength are models until physical
  implementation validates them. A feasible timed-out result is not an optimum.

The existing `experiments/switch_study/exact.py` is a research reference, not a
production complete mapper: it solves bounded routing for one *fixed*
placement. UNSAT there rules out only paths within K steps for that placement;
it does not prove the program cannot fit the chip. Research scripts should not
label timeout or N failed candidate placements as a hardware impossibility.

The C++/CIRCT backend should use a solver's native C/C++ API or a documented
solver interface rather than introduce a permanent CVXPY/Python dependency.
A solver's status and witness must remain explicit. The Python study is retained
until the new backend and its verification demonstrate parity; it is not
invoked by the normal compiler today. Avoid requiring a commercial solver for
basic builds. These are architectural choices to implement and evaluate, not
claims that joint SAT placement/routing or MILP optimization already exists.

## First protocol-level capture slice

`parallel_receive` describes an external edge, ordered input pins, a minimum
edge period, data setup and hold guarantees, explicit arming/payload/drain edge counts and the required padding value. It does not name
hardware tiles. `spatial.parallel_receive` carries these properties as typed
CIRCT attributes; its verifier checks the edge, distinct input pins, pin
resolution and positive timing, independently of target fit. A structured
source attribute remains attached temporarily for compatibility.

The Python window lowering currently supports exactly one 4-line receiver on
rising edges with `(arm_edges, symbols, drain_edges) = (1, 8, 3)` with zero padding and minimum
period at least 60 chip clocks, with at least 30 clocks of input setup and hold. That implementation uses the measured
three-shifter/two-samples-per-edge schedule. Other cases report a **compiler**
limitation, not a hardware impossibility. The generated interface describes
three physical streams; `lowering.parallel.decode_capture` reconstructs the
four logical lane bytes. This bounded capture is not a continuous stream,
SD block receiver, or CRC implementation. Test-plan assertions are converted
to physical stream assertions for the existing RTL test runner.

Set `SPATIAL_CIRCT_LIB` to the built `libspatial_frontend.so` for the Python
mapper to visit verified CIRCT operations directly without JSON serialization.
Most operations still carry generic source dictionaries; stronger types and
semantic checks in CIRCT remain necessary. Source validity is distinct from
whether placement, routing and timing can satisfy a window-chip target.
