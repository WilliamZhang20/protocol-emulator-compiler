# Experimental mapped timing contract

This is a narrow first timing IR, not a general protocol timing proof. A JSON
contract names a logical edge, the machine transition it must trigger, the
output pad and a deadline in sampling edges. The checker compiles the source,
finds the actual placed actor, verifies its input transition and constant
state output, follows both routed nets to their mapped sinks, and emits a
versioned JSON timeline with assumptions. It currently accepts only the
registered-actor `mesh_3x5_A3H` target and the edge-to-actor-to-open-drain-pad
path shape; other mappings fail closed.

```sh
python3 experiments/timing/fabric_timing.py mesh_3x5_A3H examples/fabric/i2c_target.spt experiments/timing/i2c_ack.json --output /tmp/i2c-timing.json
python3 -m unittest discover -s experiments/timing -p 'test_*.py' -v
```

The example uses a six-clock deadline as a **test assumption**, corresponding
to the `half: 6` peer, not a claim that this is the I2C specification or that
the whole I2C transaction is valid. The path model predicts the low output
at the fifth sampling edge after an input stable before the first edge. It
assumes the machine is already in WAIT, no interfering event takes precedence,
the chip is running, and the combinational routes meet their clock period.
Asynchronous phase, metastability, pad delays, setup/hold at the external peer,
transaction reachability, preceding address comparison, and the rest of I2C
are outside this check. ASIC STA and pin-level tests remain necessary.

`tb_ack_timeline.sv` checks the cycle model against the real `io_tile` and
`mesh_logic` RTL. For example, with Icarus installed:

```sh
iverilog -g2012 -s tb_ack_timeline -o /tmp/ack.vvp experiments/timing/tb_ack_timeline.sv ../protocol-emulator/src/io_tile.v ../protocol-emulator/src/mesh.v
vvp /tmp/ack.vvp
```

Next extend this IR to source-level named pin timelines, other path shapes,
source-to-mapping correspondence, clock-phase intervals and physical delay
models; then add explicit stream rate/buffering contracts. Until then a passing
result is conditional evidence for this particular mapped response only.
