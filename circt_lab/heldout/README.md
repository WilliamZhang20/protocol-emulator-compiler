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

**What fixes it**, in order of cost:

1. **Compiler (contract change, no hardware).** Model `level_to_pad` and
   `pad_to_sample`. A `sample X at T.rise|fall`, where T's level drives an
   output pin, then has a known pin-time skew. Either compensate it with a
   sample timer phase-shifted by the skew (one more timer: SPI would use
   4/5), or refuse when the skew exceeds the margin, and state it. This
   also turns mode 0's accidental pass into a checked one.
2. **Hardware for CPOL=1:** an output-invert bit per pad (zero lag, no
   path through the switches) or a timer idle-level bit. Either removes
   the extra cycle. The fix is a few latches, not a cell, so it doesn't
   need a blank cell position.

## Spare capacity so far

| family | shifter | timer | logic | crc | tracks |
|---|---|---|---|---|---|
| async serial (16) | 2/2 | 2/5 | 0/3 | 0/1 | 7 |
| SPI controller (10) | 1/2 | 3/5 | 1/3 (3–4 LUTs) | 0/1 | 11–13 |

The blank positions (cells 0 and 8, `NONE`) are where added elements go.
The first candidate the matrix points to is a **third shifter**, because
shifters saturate first. That is to be confirmed by families that combine
functions (serial + SPI on one chip, line-coded packets with CRC), which
are next.

## Next families

- **Line-coded packets:** NRZI, Manchester or bit stuffing, with CRC
  polynomials and widths. Stresses the CRC cell, shifter coders and LUTs.
- **Handshakes:** I2C-like open drain, with an ACK turnaround and clock
  stretching.
- **Combinations:** two protocols on one chip, to measure the binding
  resource and justify filling the blank cells.
- **Peer options for the physical layer:** baud drift ±2%, device
  clock-to-out, host delay.
