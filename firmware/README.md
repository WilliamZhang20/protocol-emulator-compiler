# Board firmware

`micropython/spatial_host.py` loads a compiled program into the
protocol-emulator chip from a board's microcontroller. It replays the
compiler's load sequence, `NAME.load.json`, written by `spatial build` /
`backend/build.py` next to `NAME.hex` (see `backend/hardware/load_sequence.py`).

Every host loads a program the same way, by replaying that file:

| host | where |
|---|---|
| chip test at the pins (RTL simulation, gate level) | RTL repo `test/cocotb_tests/test_chip.py` |
| FPGA package (KV260, JTAG) | protocol-emulator-fpga `tools/build_mesh_edgeio_d_programs.py` (to move to `load.json`) |
| Tiny Tapeout demo board (RP2040, MicroPython) | `micropython/spatial_host.py` here |

This file exists because the KV260 run once failed USB: that package's
hand-written loader skipped CRC register 6, which the simulated host wrote.
A host should never re-derive the load.

## On a Tiny Tapeout demo board

Copy `spatial_host.py` and the program's `NAME.load.json` to the board, then:

```python
import json, spatial_host
seq = json.load(open('uart.mesh_3x5_edgeio_d.load.json'))
link = spatial_host.bring_up_tt_demoboard('tt_um_protocol_emulator', 50000000)
spatial_host.load(seq, link)     # hold + clear, configuration, PE registers
spatial_host.run(seq, link)
```

`bring_up_tt_demoboard` uses the ttboard SDK (tt-micropython-firmware):
`DemoBoard.get()`, `tt.shuttle.<project>.enable()`, `clock_project_PWM`,
`reset_project`, `ui_in`, `uio_in`, `uio_oe_pico`, `uo_out`. The RP2040
drives `ui_in` and `uio[4:1]` (command and strobe) only; the chip's protocol
pads `uio 0, 5, 6, 7` stay with the chip and its peers.

**Status:** tested against a pin-level model of the chip's host link
(`backend/test_host_firmware.py`: command decode, nibble mode, strobe
timing, reload without reset) and a stand-in for the ttboard SDK. It has not
run on a physical demo board. Check the SDK names against the board's
firmware version before relying on it.

## Other boards

`spatial_host.Pins` is the whole board interface: `set_link(data, op,
strobe, narrow)`, `read_out()`, `wait_clocks(n)`. A board that can drive
the chip's `ui` and `uio[4:1]` and read `uo` implements those three and
reuses everything else.
