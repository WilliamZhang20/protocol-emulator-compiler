# CIRCT fabric lowering handoff

## Current slice

The in-progress branch `work/circt-frontend-window` adds a typed
`spatial.window.capture` operation for the bounded four-input receive schedule
used by `spatial.parallel_receive`. The Rust frontend still owns source parsing
and helper expansion. The CIRCT bridge materializes and verifies the typed
fabric op, exports it in `fabric_ops`, and `backend/lowering/parallel.py`
uses that op to select the existing implementation. The typed op carries the
ordered host stream names (`d0`, `d1`, `d23`); Python consumes these names
and typed resource-role requests for two lane shifters, a paired shifter, a
timer, and a counter. CIRCT now expands the capture into ordinary frontend
items (flag, resource tiles, registers, streams) and derives their connection
records. Python target lowering consumes these records directly; the previous
source-based Python expansion remains selectable with
`build(..., use_circt_fabric=False)` as an independent reference.

This is a narrow initial slice, not a CIRCT replacement for Python lowering.
Target-capacity validation, placement, routing, and configuration emission
still run in Python.

## Evidence checked

- `python3 -m py_compile backend/build.py backend/lowering/parallel.py backend/test_parallel_receive.py` passes.
- `cargo fmt --check` passes.
- `git diff --check` passes.
- In the Ubuntu 24.04 Apptainer environment with the pinned CIRCT 1.164 build,
  `backend/test_circt_frontend.py` passes, including invalid-op verification.
- In that environment, `backend/test_parallel_receive.py` passes. It compares
  exact emitted configuration bits, plans, interface descriptions, bindings,
  netlist blocks, and consumers between typed-CIRCT and Python-reference paths.
  It also compares normalized expanded items and generated connection records.
- The normalized comparison covers 11 expanded items and 20 generated
  connection records. Generated items are tagged separately from source items;
  generated-name collisions are rejected before mapping.
- The generated `.hex` files for `sd_parallel_receive.spt` and its explicit
  `sd_4bit_interleaved.spt` implementation match byte-for-byte.
- The heldout SD source is only a **bounded capture prototype**: one framed
  byte per lane with an arming edge and drain edges, at a minimum 60-chip-clock
  data-edge period. It is not a complete SD receiver (no continuous block
  transfer, command/response handling, buffering contract, or four-lane
  CRC16).
- Fresh Icarus pin runs against the isolated RTL snapshot at
  `4e46b44b7caf7836b6b01eab33a6aac4ff51c693` passed all three data patterns for
  both `sd_parallel_receive_test` and `sd_4bit_interleaved_test` using configs
  freshly emitted by the current CIRCT expansion. The runs used the heldout
  modules and the RTL repo's OSS CAD Suite. A separate exploratory Verilator
  run failed to receive bytes and is not comparable: it used a different
  simulator setup. Do not describe that run as a confirmed RTL failure.
- The source test runner's intended entry point is
  `experiments/heldout/test_window_protocol_components.sh`, which builds each
  source and runs its named test module. For a clean fresh pin regression, use
  the RTL checkout's current supported environment and set `RTL_ROOT` and
  `SPATIAL_FRONTEND`; do not substitute the generic `test_mesh_compiled`
  runner for the named heldout module.

## Next steps toward CIRCT-owned lowering

Proceed one operation family/pass at a time. Keep Python as the independent
reference until every pass has exact parity and the applicable physical test
passes.

1. **Make the current op boundary robust.** Keep unsupported schedules as
   source operations with precise diagnostics. Ensure the verifier checks the
   source declaration relationships and all typed attributes; add explicit
   malformed typed-op and duplicate-op cases. Avoid silently dropping an
   unsupported `parallel_receive` when a typed op was expected.
2. **Add target-legality checking.** The op represents the selected resources,
   pins, streams, and schedule, and CIRCT emits the expanded design records.
   Add a separate target-legality pass that checks resource counts and timing
   limits against a target description before mapping. The op verifier today
   checks request shape and schedule contract, not target capacity.
3. **Port fabric mapping in stages.** Placement, routing, and configuration
   emission still run in Python. Start by moving one mapping stage only after
   defining its target-independent input/output records; retain Python as an
   oracle and compare deterministic placements/routes before configuration.
4. **Port configuration emission after mapping parity.** Compare the exact
   bit vector and decoded tile fields for a small corpus, including
   `sd_parallel_receive` and its explicit `sd_4bit_interleaved` counterpart.
   Keep deterministic seeds and report the first differing tile/field.
5. **Run pin-level regressions per supported family.** At minimum rerun the
   three SD capture patterns on Icarus using the named test module; also retain
   direct interleaved capture as an implementation control. Do this for each
   later operation family, then exercise the gate-level-safe top-level tests
   where the RTL supports them.
6. **Expand gradually.** Only after an operation has verifier coverage,
   reference parity, exact config parity, and pin evidence should its Python
   lowering be deprecated. Repeat the same staged process for the next fabric
   behavior; do not migrate placement/routing wholesale as part of this slice.

## Working tree

The implementation and test changes are currently uncommitted. Review
`git status` before editing: the separate RTL checkout also has active local
changes and is not part of this compiler handoff change.
