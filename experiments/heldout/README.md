# Held-out protocol matrix (2026-11-28)

The goal: measure how much of the protocol space the actor chip
(`mesh_3x5_A3G`, GDS passed) covers, and how much spare capacity it has,
with protocols the compiler and the chip were never tuned on.
`run.py FAMILY N` does four things:

1. Samples specs from a family's parameter space.
2. Writes the `.spt` a user would write for each spec.
3. Compiles each for the contract.
4. Runs the program at the mesh pins against a **reference peer**
   configured from the same spec. The peer is written from the protocol
   description, not from the program.

Every outcome gets one class:

| class | meaning | evidence required |
|---|---|---|
| pass | passes at the pins | the peer's referee rules too |
| language | the frontend can't express it | the frontend's error |
| hardware | resources or connectivity | lowering or mapper counts, or exact routing (SAT) UNSAT on the N best placements within K steps. The bounds are printed; this is not a proof over every placement |
| mapping | the hardware has it, the compiler doesn't find it | the exact router routes a placement the compiler failed on, or the lowering refuses something the hardware has |
| timing | compiles, fails at the pins | diagnosed from the pin trace |

Each passing case also records spare capacity: cells used per kind, LUTs
and track segments.

## Family 1: framed asynchronous serial (`serial_family.py`, peer `serial_device`)

The space:
- data bits 5–8, MSB or LSB first;
- parity none, even or odd;
- 1–2 start bits, 1–2 stop bits;
- normal or inverted line;
- bit time 3–217 clocks.

**16 random cases (seed 7): 16 pass**, bit times as short as 4 clocks
included. Every case uses shifters 2/2, timers 2/5, logic 0/3 and 7 track
segments. The shifters are the saturated resource: anything needing a
third serial channel beside a full-duplex link is a hardware gap.

Found on the way:
- **mapping (fixed):** `data(n, lsb_first)` was accepted by the frontend
  and refused by the fabric lowering. LSB-first is the shifter's default.
- **language (by design, noted):** `first: BIT / 2` is refused for odd
  bit times (whole cycles only). .spt has no rounding, so the mid-bit
  point is computed by hand (`const MID = 5 cycles`).

## Family 2: SPI controller, all modes (`spi_family.py`, peer `spi_device`)

The training programs have mode 0 only.

**Mode 0: passes.** At HALF=4 it passes with **zero margin** (below).

**Mode 1 (CPHA=1): passes, 1 and 3 bytes.** It needs `lead` (the first
shift presents bit 0) **and** `end_on_sample` (the word ends at its last
sample, not at a ninth shift edge). `lead` alone gives one extra SCK
cycle per word. That was the program's error, not a gap. A lint could
catch it: shift on the leading edge without `end_on_sample`.

**Modes 2 and 3 (CPOL=1): not covered.**
- **compiler (fixed):** the lowering silently dropped a timer's
  `idle: 1`. `grid_timer`'s level always idles at 0, so it compiled and
  drove SCK with the wrong idle level. It now refuses with a fix-it
  message. `ethernet_tx.spt` also relies on `idle: 1` and would have been
  miscompiled once its CRC inputs were lowered.
- **language:** the fix-it route (`reg sck_n init 1 = !sck_clock.out`)
  costs a cycle: a pin copies one signal. `sample: miso at sck.rise`
  (the output pin's own edge) is refused, because an output pin's level
  is not an input.
- **timing (diagnosed from the pin trace):** with SCK one cycle later,
  MISO comes back shifted by one bit. The trace shows why, and it applies
  to mode 0 too.
  - `sample: miso at sck_clock.rise` samples MISO, *at the pins*, about
    3 clocks before SCK's rise at the pin: the timer→pad output path plus
    the MISO input synchronizer.
  - The contract models only `edge_to_sample` and `start_to_shift`, and
    `pin_reference` corrects only `tick`-driven samples.
  - At HALF=4 the sample lands on the very clock where MISO changes
    (SCK fall + 1). Any extra cycle flips it: the reg on SCK, or a real
    device's clock-to-out time.

  Mode 0's pass is luck of alignment, not a timing guarantee.

Mode 0 trace (pins from CS low; MOSI identical in both runs, so the
internal timer is the same):

```
SCK direct (passes)    sck  0000000111100001111...    rise @7, fall @11, @19
                       miso 111000...0001111          changes @20 = fall + 1
SCK via a reg (fails)  sck  0000000011110000111...    rise @8, fall @12
                       miso 1110000000000111          changes @13 = fall + 1
```

**Fixed in the compiler (2026-11-29, no hardware).**

The cycle table from the mode 0 trace:
- the SCK pad equals the timer level, with no lag;
- the shifter's sample strobe coincides with the SCK pad edge;
- the shifter's `in_bit` follows the MISO pad by exactly 3 clocks.

A3G's contract now carries `pad_to_sample: 3`. `fabric_lower.pin_exact_samples`
handles every shifter that samples a pin at `T.rise|fall`, where T's level
drives an output pin directly or through a one-LUT register copy:
- the sample moves by 3 clocks, plus 1 for the register copy, onto a
  derived timer: same start and stop, every 2 periods, `first` moved;
- this costs one timer from the pool of five;
- two bounds are refused with their numbers. The moved sample must come
  before T's next edge (delay < every). A word that ends at its sample
  (`end_on_sample`) and stops T must also stop it before that edge
  (delay + 1 < every).

| SPI mode | HALF | result |
|---|---|---|
| 0 | 3 | hardware: `sck_clock needs every >= 4 cycles` |
| 0 | 4, 8 | pass (the sample now at the SCK edge; was zero margin) |
| 1 | 4 | hardware: `needs every >= 5` (end at sample stops SCK) |
| 1 | 5, 8 | pass |
| 2 (inverted SCK via reg) | 4 | hardware: `needs every >= 5` |
| 2 | 5, 8 | pass |
| 3 | 5 | hardware: `needs every >= 6` |
| 3 | 6, 13 | pass |

All four SPI modes are now covered on A3G, each with a stated minimum SCK
half period (mode 0: 4, mode 1: 5, mode 2: 5, mode 3: 6 clocks).

Two committed programs change: `spi` and `jtag` (TDO at TCK rise). Both
pass at the pins; the other 24 A3G images are byte-identical.

Still open:
- **Hardware for faster SPI:** an output-invert bit per pad (CPOL=1
  without the register) and a sample-delay field in the shifter (no
  derived timer, no bound from the shift order). A few latches each, not
  a cell.
- **Language:** `idle: 1` on a timer could lower to the register copy
  automatically. The program then wouldn't need `reg sck_n`.

**Margin (measured).** The reference device got a clock-to-out option
(`spi_device(..., delay: D)`): MISO changes D clocks after its shifting
edge. Mode 0 sweep, 3-byte transfers, with the correction (A3G) and
without it (the same contract minus `pad_to_sample`):

| HALF | device delay passing, before | with the correction |
|---|---|---|
| 4 | 0 only | 0–3 |
| 8 | 0–4 | 0–7 |

With the correction the chip tolerates a device output delay of up to
HALF − 1 clocks (the whole half period); before, HALF − 4. The 3 clocks
regained are the input path: 60 ns at 50 MHz.

## Family 3: two or three protocols on one chip (`combo_family.py`)

Prefixed async serial links (TX, RX or full) and an SPI controller in one
program, each tested against its own reference peer.

**Frontend gap found and fixed.** `spatial test-plan` refused 23 of 40
combinations with the legacy 8x4 chip's counts ("the chip has only 4
timers", "no channel to the computer is left"). A plan needs no image,
so plan mode no longer applies them. Existing plans are byte-identical;
all 40 combinations plan.

**Results on A3G (13 combinations):**

| combination | result |
|---|---|
| two receivers; a receiver and a transmitter | pass (shifters 2/2, timers 2/5, logic 0/3) |
| any two transmitting parts (UART TX + SPI, UART TX + UART TX, UART full + SPI, ...) | **hardware: "2 transmit streams; the word network has one reader into a shifter"** (10 of 13) |
| three receivers | hardware: shifters 3 > 2 |

The binding resource for combined protocols is **the single transmit
path**, not shifters. In the RTL every cell has its own path *to* the host
(`host_valid`/`host_byte`), which is why receivers combine freely. Bytes
*into* a shifter come only from the one SRAM stream reader over the word
network (`mesh_soc` `m_rd_data`). A third shifter in a blank cell would
fix only the three-receiver case; every transmit combination would still
fail.

**Reclassified: a mapping gap and a missing status bit, not a missing path.**
A per-shifter host write port already existed: every shifter outside the
word network takes its bytes from a one-byte holding register, `held`
(mesh.v parameter register 7, the register `load` uses). The compiler did
not lower a second stream through it, because the host could not see when
the register emptied. On the receive side, the per-cell bytes
(`host_valid`/`host_byte`) existed in the mesh but were unconnected at the
chip (`project.v`): only the testbench read them.

RTL `experiment/held-status` makes both host-readable (mesh_host 0x20/0x21
holding registers full; 0x22/0x23 receive registers full; 0x24/0x25
overrun; 0x30+c the received byte, the read popping it): a few flops per
shifter cell and a read mux. The contract says so (`host.held_status`).
The lowering now gives the reader to a `via` argument first and the writer
to a function result first. Each further elastic stream uses its shifter's
holding or receive register, paced by the host. `examples/uart_pair_tx`
(reader plus holding register) and `uart_pair_rx` (writer plus receive
register) pass at the mesh and through the chip's own host pins.
Coverage on A3G goes from 27 to 30 compiled (`io_saturation`, two transmit
streams, now compiles).

**Results on A3G with held status (16 combinations, seed 11):** no
combination is refused for a path any more. Every refusal is a resource
count:

| binding resource | combinations |
|---|---|
| shifters (3–5 > 2) | 11 |
| timers (6 > 5, merged timer/counter pool) | 9 |
| I/O drive (5 > 4) | 1 |

(Several are short of more than one resource.) **This is the case for the
blank cells: one more shifter and one more timer in cells 0 and 8**, as the
user directed, with nothing else needed first. The every-port-at-once test
(`combo_family.py` now adds one whenever two serial ports combine) runs all
streams concurrently.

**Measured, before any GDS** (`fabric_arch.blank_fill_meshes`, the same 16
combinations; `run.py --contract`): with cell 0 a shifter and cell 8 a timer
(A3H), or the other way round (A3Hb), **9 of 16 pass at the pins** (from 0),
three serial ports at once among them. The other 7 need a fourth shifter
or a seventh timer (or a fifth I/O drive), more than one cell of each. The
two orders route the same, so the choice between them is physical.

**A3H is now a chip** (RTL `experiment/blank-fill`): A3G with a shifter in
cell 0 and a timer in cell 8. Every chip program compiles for it, plus
`examples/uart_trio` (three serial ports at once, which A3G refuses for
shifters 3 > 2), which passes at the mesh and through the chip's host
pins. Coverage is 31 programs against A3G's 30. Local liberty-mapped
synthesis gives +14.7% (369.6k against 322.2k µm²), about 456k
post-PnR. That is near A3B's 475.6k, which passed GDS.

A mapping miss on the way: `i2c_target_rw` did not route on A3H within
400 placements, although A3G's placement routes on A3H as it stands
(checked). A3G itself needed 279 tries, and the larger fabric has more
legal placements. `fabric_map.compile_designs` now continues past the
400 tries: the rest of the first sample pool, then fresh pools, up to
1,200 more. The first 400 are unchanged, so no committed image moves. A3H's
`i2c_target_rw` routes at try 529.

Silicon note: a host-fed stream costs one host link round trip per byte
(several link commands to poll and write). At a fast line rate a slow host
leaves gaps on transmit, which an elastic stream allows, and overruns on
receive, which are flagged in 0x24/0x25 and checked by the chip test.

## Family 4: line-coded frames with a CRC (`coded_family.py`, peer `coded_device`)

A frame is sync bytes, payload bytes (LSB first) and a CRC tail (the
complemented register, MSB first), line-coded NRZ, NRZI or Manchester
(IEEE), with optional bit stuffing after 5 or 6 ones. The peer
(`test/peers/coded.py` in the RTL repo) is written from the coding
definitions; its CRC is checked against the published check values
(CRC-32 0xCBF43926, CRC-16/USB 0xB4C8).

**Result on A3G: 16/16 pass**, covering NRZ/NRZI/Manchester, stuffing 5
and 6, CRC-5/USB, CRC-8, CRC-16/USB, CRC-16/CCITT and CRC-32, bit times 4–34,
1–2 sync bytes and 1–6 payload bytes. Use: crc 1/1, shifter 1/2, timer 1/5,
logic 0/3.

Findings:

- **A silent miscompile, fixed.** The language's CRC `start: ones|zeros`
  was ignored by `fabric_lower`, which always started at ones. A CRC-8 frame
  with `start: zeros` compiled and the device rejected every frame at the
  pins. The lowering now honours `start` and refuses any other value.
  The committed images are unchanged (coverage counts 27/2/15 as before).
- **Language:** `check` (the residue) is required even for a
  transmit-only CRC. The generator computes it; a transmit-only CRC
  should not need it.
- A3G has one CRC cell, so a coded transmitter and a coded receiver on one
  chip would need a second (not yet measured).

**Receive side** (`dir: rx`): the chip decodes (NRZ, NRZI or Manchester),
removes stuffing and checks the CRC itself (`check_crc` tags the frame's
last byte), against `coded_device`'s transmit mode, which is built from the
same definitions and loopback-checked against its receiver. Each program
has a good frame (error 0) and one with a payload bit flipped after the CRC
(error 1). Findings:

- **Framing by a quiet line is a hardware limit except for Manchester.**
  `end_follows` needs the end before the next word's first sample, about a
  bit after the frame. A quiet NRZ/NRZI line shows only after more bits
  than stuffing allows (6–14). The trace: the six words arrive, the
  receiver starts a seventh from the idle line, gets a stuffing error, and
  the end comes too late, so no packet is delivered. Manchester notices
  idle within a bit and works. NRZ/NRZI frames here are length-delimited (a
  word count), as a length field allows; idle-delimited HDLC-style framing
  needs an end that can retract a started word (RTL), or SE0-like
  signalling.
- **Timing:** with the word count as the end, every frame was tagged bad.
  The CRC takes the last bit a clock after its sample, and `check_crc`
  reads it at the end. One register of delay on the end fixes it. The
  compiler could enforce this distance.
- **My program bug, not a gap:** an NRZI receiver must set `idle` (the
  decoder's starting reference); the default 0 misdecodes a line that idles
  high.
- **Compiler crash fixed:** a register copying a LUT register (`reg b = a`
  where `a` is a LUT) hit a KeyError; it now falls back to a LUT.


## Family 5: I2C handshakes (`handshake_family.py`, peers `i2c_controller`, `i2c_target`)

Open-drain SCL and SDA, both roles.

**Target** (a random 7-bit address, exact or an aligned range of 2 or 4
via the address mask, at the reference controller's random half period and
SDA hold; scripts of writes, reads, register reads with a repeated START,
and another address followed by a recovery transaction): **13/14 pass** on
A3G. It uses all 3 logic cells and both shifters, and no timers.
The failure is timing with a measured bound: the target changes SDA about
5 clocks after the SCL fall it sees (3 through the pad, then its machine and
the pad out). At half 5 that lands in the high phase (the referee: SDA
changed while SCL was high), so **half >= 6 clocks** (about 4.2 MHz SCL at
50 MHz). That is far inside I2C's data valid times (Fm+ allows 450 ns; this
takes about 100 ns).

**Controller** (a random SCL half period, register reads and NACKs against
the reference target, which can stretch SCL after each acknowledge). There
are three forms of the same bus behaviour:

| form | outcome | gap |
|---|---|---|
| `helpers` (as `examples/i2c.spt` is written) | 6/6 refused | mapping: helper functions were not inlined (L3; now inlined, so it meets the `inline` form's limit) |
| `inline` (helpers written out) | 4/4 refused | mapping: a host step after the transaction started (a call is one transaction); before that, a run-time `repeat count - 1`, and the language forbids a function deciding on its own arguments |
| `split` (one exported call per bus operation, sequenced by the host) | 6/6 pass (half 8–50, stretching up to 300 cycles) | none |

So the hardware runs I2C controllers. The remaining gap is a compiler
transformation: split a compound function at its quiescent points (after a
`wait X.done` with every timer stopped and the pins static). The host may
pause there, because the controller owns SCL and holds it low between
operations. That is the "host-sequenced where pauses are safe" case of
function calls.

Found and fixed on the way:

- **Silent miscompile:** a `load` into a frame of more than 8 data bits was
  cut to 8 bits (mesh.v's holding register is one byte). A 9-bit word
  (address and acknowledge) lost its top bit, and the generated tests with
  addresses below 0x40 passed by luck. The lowering now refuses such a load
  (hardware: a loaded value is one byte), checked against every frame the
  shifter can have at that call.
- **Timer `hold` lowered** (clock stretching): grid_timer mode 0 pauses
  while `aux` is high. The language's hold (the legacy timer's) freezes only
  while the level is high, so aux = `out && hold`; on a pulse timer, `idle`
  sets the resting level the hold reads.
- **Constant bit lists** in `load([0, 0, 1])` become the word the frame's
  order sends first bit first.

## Spare capacity so far

| family | shifter | timer | logic | crc | tracks |
|---|---|---|---|---|---|
| async serial (16) | 2/2 | 2/5 | 0/3 | 0/1 | 7 |
| SPI controller (10) | 1/2 | 3/5 | 1/3 (3–4 LUTs) | 0/1 | 11–13 |
| coded frames (16) | 1/2 | 1/5 | 0/3 | 1/1 | — |
| I2C target (14) | 2/2 | 0/5 | 3/3 (6 LUTs) | 0/1 | 23 |
| I2C controller, split (6) | 2/2 | 2/5 | 2/3 (7 LUTs) | 0/1 | 16 |

The blank positions (cells 0 and 8, `NONE`) are where added elements go.
The first candidate the matrix points to is a **third shifter**, because
shifters saturate first. That is to be confirmed by families that combine
functions (serial + SPI on one chip, line-coded packets with CRC), which
are next.

## Next families

- **Line-coded receivers:** decode, unstuff and check the CRC residue on
  the chip.
- **Compound host functions:** split at quiescent points in the compiler,
  then rerun the `helpers` and `inline` controller forms. Three pieces:
  host steps after a `fire` at a quiescent point (a mid-call mode switch for
  the sample route); host loops in plans (`for b in payload`, a run-time
  `repeat`) in the plan executor; and the NACK test `if X.post_bits & 1 ==
  1`. The host has no direct read of post bits, but a post bit unequal to
  the frame's post value tags the word as an error, which reaches the host as
  a packet error (`pk_err`). Because the post value is both the bit driven
  (1, released) and the bit checked, the tag marks an ACK, not a NAK. So the
  test is "no error tag", with each byte ending a packet. That is a mapping
  (the hardware has it); the split form's separate 1-bit `ack` call is the
  other way.
- **Peer options for the physical layer:** baud drift ±2%, device
  clock-to-out, host delay.

## Window ASIC: SD four-line capture alternative (2026-12-01)

The four-shifter source `sd_4bit_rx.spt` fails because the window ASIC has
three shifters. This rules out that assignment, not four-bit SD support.
`sd_4bit_logic_probe.spt` places three receive shifters and an eight-register,
clock-enabled DAT3 shift chain in one logic tile. The independent peer sends
three patterns on all four inputs; the three shifter bytes reach the host and
the DAT3 byte is clocked out through a diagnostic pad. All three tests passed
at the pins of `experiment/windows-edge` RTL `4e46b44b7caf7836b6b01eab33a6aac4ff51c693`.
The first clock arms the shifters, the following eight sample data, and seven
additional clocks read the diagnostic chain. This checks capture and routing,
not continuous SD block throughput, SD command/response handling, delivery of
DAT3 to SRAM, or the four parallel CRC16 checks. The diagnostic pad is not a
proposed host interface. Finding a complete data and CRC mapping is still open.

The same window RTL also passed `qi_biphase_tx.spt` and `cec_header_tx.spt`
with independent pin observers. In both cases the host supplies pre-encoded
waveform levels: these tests cover a Qi differential-biphase envelope and a
single CEC poll-header waveform, respectively, not autonomous encoding,
receiver behavior, CEC arbitration or ACK handling, or analog interfaces.

`ble_advertising_sync.spt` sends and checks the LE 1M advertising preamble
and access address as digital levels at 1 Mbit/s. This passed at the window
RTL pins. It does not send an advertising PDU, CRC24 or whitening, and does not
provide the required RF PHY; it is a synchronization-prefix test, not a BLE
implementation.

A second alternative, `sd_4bit_interleaved.spt`, time-shares the third
shifter: after each SD clock edge a timer generates two sampling pulses, and
registered logic selects DAT2 then DAT3. DAT0 and DAT1 use one shifter each.
At the window RTL pins, three independent four-byte patterns passed: the host
received DAT0 and DAT1 as bytes and received DAT2/DAT3 interleaved into three
bytes, including a two-bit framing prefix and padding. The peer supplied an
arming clock, eight payload clocks, then three drain clocks; payload clocks were
60 chip clocks apart (about 833 kHz at 50 MHz). The host must deinterleave the
paired stream. This shows a host-readable four-lane building block, not a full
SD block receiver: continuous transfer, data framing, clock-rate limits,
buffering, responses and four-lane CRC16 remain unverified.

`sd_parallel_receive.spt` expresses the bounded four-line capture without
shifter, timer, counter or mux declarations. Rust emits a parallel-receive
operation; optional CIRCT verification and the Python target lowering choose
the three-shifter implementation. The three source-level capture assertions
are lowered to physical stream assertions and pass at the window RTL pins.
The logical host adapter handles one zero-padded framed eight-symbol capture, not an
unbounded stream or complete SD block.
