"""Held-out protocol family 2: SPI controller in any mode (CPOL, CPHA),
any SCK half period, MSB or LSB first, 1-4 byte transactions. The training
programs have mode 0 only. Reference peer: `spi_device` (test/peers/spi.py,
written from the SPI modes, MSB first), so LSB-first is not sampled.
"""
import random


def sample(rng):
    return {'mode': rng.randrange(4), 'half': rng.choice([2, 3, 4, 5, 8, 13, 20]), 'n': rng.randint(1, 4)}


def name(s):
    return f"spi_m{s['mode']}_h{s['half']}_n{s['n']}" + (f"_d{s['delay']}" if s.get('delay') else '')


def program(s, rng):
    cpol, cpha = s['mode'] >> 1, s['mode'] & 1
    # The timer's level idles at 0, so CPOL=1 drives the pin inverted: the
    # pin's leading edge (a fall) is the level's rise.
    lead_edge, trail_edge = 'rise', 'fall'
    # (a pin copies one signal, so the inversion is a reg: one cycle later)
    sck = 'sck_n' if cpol else 'sck_clock.out'
    inv = '\nreg sck_n init 1 = !sck_clock.out\n' if cpol else ''
    shift, samp = (lead_edge, trail_edge) if cpha else (trail_edge, lead_edge)
    # CPHA=1: the first shift presents bit 0 (lead), and the word ends at its
    # last sample, not at a ninth shift edge (end_on_sample).
    lead = '\n    lead,\n    end_on_sample,' if cpha else ''
    tx = [rng.randrange(256) for _ in range(s['n'])]
    rx = [rng.randrange(256) for _ in range(s['n'])]
    dl = f", delay: {s['delay']}" if s.get('delay') else ''
    h = lambda xs: '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'
    return f"""// Held-out: {name(s)} (generated, heldout/spi_family.py)
clock 50 MHz
const HALF = {s['half']} cycles

pin cs: out = cs_n
pin sck: out = {sck}
pin mosi: out = bits.out
pin miso: in

event begin, finish
{inv}
reg selected = begin || (selected && !cs_off.tick)
reg cs_n init 1 = !selected

counter sent {{ count: bits.word, clear: begin }}
reg open = begin || (open && !(sent.at_least && bits.busy))

timer sck_clock {{ every: HALF, run: bits.busy until bits.done }}
timer cs_off {{ every: HALF, pulse, run: finish until cs_off.tick }}
timer gap {{ every: 4 cycles, pulse, run: cs_off.tick until gap.tick }}

shifter bits {{
    frame: [data(8, msb_first)],{lead}
    start: open,
    shift: sck_clock.{shift},
    sample: miso at sck_clock.{samp},
}}

export fn transfer(data: bytes via bits) -> bytes via bits {{
    sent.limit = data.len - 1
    fire begin
    repeat data.len {{ wait bits.word }}
    fire finish
    wait cs_off.tick
    wait gap.tick
}}

always "SCK only moves while CS is low" {{ sck.changed implies cs == 0 }}

test "exchanges bytes with a mode {s['mode']} device" {{
    attach spi_device(cs: cs, sck: sck, mosi: mosi, miso: miso, mode: {s['mode']}, replies: {h(rx)}{dl}) as device
    expect transfer({h(tx)}) == {h(rx)}
    expect device.read({s['n']}) == {h(tx)}
}}
"""
