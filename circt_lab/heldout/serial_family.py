"""Held-out protocol family 1: framed asynchronous serial (the general
UART). A spec is sampled from the family's parameter space; the program is
what a user would write for it in .spt; the reference peer
(protocol-emulator test/peers/serial.py, `serial_device`) is configured from
the same spec, independently of the program.

Space: data bits 5-8, MSB or LSB first, parity none/even/odd, 1-2 start
bits, 1-2 stop bits, normal (idle 1) or inverted (idle 0) line, bit time in
clocks (small ones are the demanding cases: the bit clock's path latency is
a larger share of the bit).
"""
import random

BITS_PER_CLOCK = [3, 4, 5, 6, 7, 9, 11, 13, 16, 23, 37, 64, 100, 217]


def sample(rng):
    return {
        'bits': rng.choice([5, 6, 7, 8]),
        'msb': rng.random() < 0.5,
        'parity': rng.choice(['none', 'even', 'odd']),
        'pre': rng.choice([1, 1, 2]),
        'post': rng.choice([1, 2]),
        'inverted': rng.random() < 0.3,
        'bit': rng.choice(BITS_PER_CLOCK),
    }


def name(s):
    return (f"ser{s['bits']}{s['parity'][0]}{s['pre']}{s['post']}"
            f"{'m' if s['msb'] else 'l'}{'i' if s['inverted'] else 'n'}_b{s['bit']}")


def program(s, rng):
    start, stop = (1, 0) if s['inverted'] else (0, 1)
    edge = 'rise' if s['inverted'] else 'fall'
    order = 'msb_first' if s['msb'] else 'lsb_first'
    par = '' if s['parity'] == 'none' else f" {s['parity']},"
    frame = (f"[{', '.join([str(start)] * s['pre'])}, data({s['bits']}, {order}),{par} "
             f"{', '.join([str(stop)] * s['post'])}]")
    mask = (1 << s['bits']) - 1
    a = [rng.randrange(256) & mask for _ in range(3)]
    b = [rng.randrange(256) & mask for _ in range(2)]
    hexl = lambda xs: '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'
    peer = (f"attach serial_device(from_chip: tx, to_chip: rx, bit: BIT, bits: {s['bits']}, "
            f"msb: {int(s['msb'])}, parity: \"{s['parity']}\", pre: {s['pre']}, pre_value: {start}, "
            f"post: {s['post']}, post_value: {stop}) as dev")
    return f"""// Held-out: {name(s)} (generated, heldout/serial_family.py)
clock 50 MHz
const BIT = {s['bit']} cycles
const MID = {s['bit'] // 2} cycles   // mid-bit, whole cycles (the language has no rounding)

pin tx: out = sender.out
pin rx: in

timer tx_bit {{ every: BIT, first: BIT, pulse, run: sender.busy until sender.done }}
shifter sender {{
    frame: {frame},
    idle: {stop},
    shift: tx_bit.tick,
}}

timer rx_bit {{ every: BIT, first: MID, pulse, run: rx.{edge} until receiver.done }}
shifter receiver {{
    frame: {frame},
    start: rx.{edge},
    shift: rx_bit.tick,
    sample: rx at rx_bit.tick,
}}

export stream send: host -> sender
export stream recv: receiver -> host

test "loopback" {{
    wire tx -> rx
    send.write({hexl(a)})
    expect recv.read(3) == {hexl(a)}
}}

test "talks to the reference device" {{
    {peer}
    send.write({hexl(a)})
    expect dev.read(3) == {hexl(a)}
    dev.write({hexl(b)})
    expect recv.read(2) == {hexl(b)}
}}
"""
