"""Held-out family 4: line-coded frames with a CRC (transmit). A frame is
sync bytes and a payload from the host, line coded by the shifter's coder
(NRZ, NRZI or Manchester; optional bit stuffing after N ones) with a CRC
tail from the CRC cell (any of the CRCs below). The reference peer is
`coded_device` (protocol-emulator test/peers/coded.py), written from the
coding and CRC definitions; its CRC matches the published check values
of CRC-32 and CRC-16/USB.
"""
import random

CRCS = {'crc8': (8, 0x07, 0), 'crc16usb': (16, 0x8005, 1), 'crc16ccitt': (16, 0x1021, 1),
        'crc32': (32, 0x04C11DB7, 1), 'crc5usb': (5, 0x05, 1)}


def residue(width, poly, init):
    """The register after a frame and its complemented tail (what a
    receiving CRC cell compares with: `check`), constant per CRC."""
    mask = (1 << width) - 1
    def step(reg, b):
        top = (reg >> (width - 1)) & 1
        reg = (reg << 1) & mask
        return reg ^ (poly & mask) if top ^ b else reg
    reg = mask if init else 0
    for b in [1, 0, 1, 1, 0, 0, 1, 0]:
        reg = step(reg, b)
    tail = reg ^ mask
    for i in range(width):
        reg = step(reg, (tail >> (width - 1 - i)) & 1)
    return reg


def sample(rng):
    if rng.random() < 0.5:
        return sample_rx(rng)
    code = rng.choice(['nrz', 'nrzi', 'manchester'])
    return {'code': code, 'stuff': 0 if code == 'manchester' else rng.choice([0, 5, 6]),
            'crc': rng.choice(sorted(CRCS)), 'bit': rng.choice([4, 6, 8, 16, 34]),
            'sync': rng.choice([1, 2]), 'length': rng.randint(1, 6)}


def name(s):
    if s.get('dir') == 'rx':
        return f"codedrx_{s['code']}{s['stuff'] or ''}_{s['crc']}_b{s['bit']}_s{s['sync']}l{s['length']}"
    return f"coded_{s['code']}{s['stuff'] or ''}_{s['crc']}_b{s['bit']}_s{s['sync']}l{s['length']}"


def program(s, rng):
    if s.get('dir') == 'rx':
        return program_rx(s, rng)
    width, poly, init = CRCS[s['crc']]
    manch = s['code'] == 'manchester'
    # The sync's first bit (LSB of 0x80, a 0) leaves the idle level: NRZ
    # and NRZI idle at 1; Manchester sends a 0 as high-low, so it idles at 0.
    idle = 0 if manch else 1
    step = s['bit'] // 2 if manch else s['bit']
    coder = []
    if s['code'] == 'nrzi':
        coder.append('nrzi')
    if manch:
        coder.append('manchester')
    if s['stuff']:
        coder += [f"stuff_after: {s['stuff']}", 'stuff_ones']
    sync = [0x80] * s['sync']
    payload = [rng.randrange(256) for _ in range(s['length'])]
    hx = lambda xs: '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'
    peer = (f"attach coded_device(from_chip: tx, bit: {s['bit']}, length: {s['length']}, code: \"{s['code']}\", "
            f"stuff: {s['stuff']}, idle: {idle}, sync: {s['sync']}, width: {width}, poly: {poly:#x}, "
            f"init_ones: {init}) as dev")
    return f"""// Held-out: {name(s)} (generated, heldout/coded_family.py)
clock 50 MHz
const STEP = {step} cycles

flag no_end = 0
pin tx: out = bits.out

timer step {{ every: STEP, pulse, run: 1 }}
shifter bits {{
    frame: [data(8)],
    idle: {idle},
    start: step.tick,
    shift: step.tick,
    {', '.join(coder) + ',' if coder else ''}
    burst, end: no_end, end_on_packet,
    crc_tail_bits: {width},
    crc_skip_bits: {8 * s['sync']},
}}
crc fcs {{ width: {width}, poly: {poly:#x}, check: {residue(width, poly, init):#x}, start: {'ones' if init else 'zeros'}, link: bits, restart: bits.done }}
export packets frames: host -> bits

test "sends a coded frame" {{
    {peer}
    frames.write_packet({hx(sync + payload)})
    expect dev.read({s['length']}) == {hx(payload)}
}}
"""


# ---- receive: the chip decodes, unstuffs and checks the CRC itself

def sample_rx(rng):
    # A receiver finds the end by a quiet line, so a code with a bounded run
    # between edges: NRZ or NRZI with stuffing, or Manchester. CRC tails are
    # whole bytes (they arrive as the frame's last words).
    code = rng.choice(['nrz', 'nrzi', 'manchester'])
    return {'dir': 'rx', 'code': code, 'stuff': 0 if code == 'manchester' else rng.choice([5, 6]),
            'crc': rng.choice(['crc8', 'crc16usb', 'crc16ccitt', 'crc32']),
            'bit': rng.choice([8, 12, 16, 34]), 'sync': rng.choice([1, 2]), 'length': rng.randint(1, 6)}


def tail_bytes(bits, width, poly, init):
    """The CRC tail as the receiver delivers it: complemented register, MSB
    first on the wire, packed into words least significant bit first."""
    mask = (1 << width) - 1
    reg = mask if init else 0
    for b in bits:
        top = (reg >> (width - 1)) & 1
        reg = (reg << 1) & mask
        if top ^ b:
            reg ^= poly & mask
    t = [((reg ^ mask) >> (width - 1 - i)) & 1 for i in range(width)]
    return [sum(t[8 * j + b] << b for b in range(8)) for j in range(width // 8)]


def program_rx(s, rng):
    width, poly, init = CRCS[s['crc']]
    manch = s['code'] == 'manchester'
    idle = 0 if manch else 1
    step = s['bit'] // 2 if manch else s['bit']
    # A frame starts with the first edge away from idle: NRZ/NRZI a fall
    # (the sync's first bit, 0, from idle 1), Manchester a rise (a 0 is
    # high-low, from idle 0).
    first_edge = 'rise' if manch else 'fall'
    words = s['sync'] + s['length'] + width // 8
    if manch:
        # Manchester: a bit without its mid-bit transition (the idle line)
        # is noticed within a bit, so a quiet line ends the frame.
        quiet = (3 * s['bit'], 'timer quiet { every: QUIET, pulse, run: rx.fall until quiet.tick, resync: rx.fall }',
                 'reg ended = quiet.tick || (ended && !rx.rise)', 'ended', 'quiet.tick')
    else:
        # NRZ/NRZI: the end must come before the next word's first sample
        # (end_follows), but a quiet line shows only after more bits than
        # stuffing allows (measured: a stray word and a stuffing error), so
        # the frame is length-delimited: a word count, as a length field
        # gives a real protocol.
        # The end one clock after the count: the CRC takes the last bit a
        # clock after its sample, and check_crc reads it at the end
        # (measured: at the count itself every frame was tagged bad).
        quiet = (0, f'counter count {{ count: bits.word, clear: bits.done, limit: {words} }}',
                 'reg ended = count.at_least', 'ended', 'bits.done')
    coder = ['code_received']
    if s['code'] == 'nrzi':
        coder.append('nrzi')
    if manch:
        coder.append('manchester')
    if s['stuff']:
        coder += [f"stuff_after: {s['stuff']}", 'stuff_ones']
    sync = [0x80] * s['sync']
    payload = [rng.randrange(256) for _ in range(s['length'])]
    bits = [(byte >> i) & 1 for byte in payload for i in range(8)]
    frame = sync + payload + tail_bytes(bits, width, poly, init)
    # A line error the CRC must catch: one payload bit flipped after the CRC
    # (the peer stuffs after flipping, so the line stays validly stuffed).
    flip = rng.randrange(8 * s['length'])
    bad = list(frame)
    bad[s['sync'] + flip // 8] ^= 1 << (flip % 8)
    args = (f"bit: {s['bit']}, code: \"{s['code']}\", stuff: {s['stuff']}, idle: {idle}, sync: {s['sync']}, "
            f"width: {width}, poly: {poly:#x}, init_ones: {init}")
    hx = lambda xs: '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'
    return f"""// Held-out: {name(s)} (generated, heldout/coded_family.py)
clock 50 MHz
const STEP = {step} cycles
{'const QUIET = ' + str(quiet[0]) + ' cycles' if quiet[0] else ''}

pin rx: in

// The bit (or half-bit) clock from the frame's first edge, sampling mid-step;
// the frame ends on a quiet line (Manchester) or after its word count.
timer step {{ every: STEP, first: {max(step // 2, 1)} cycles, pulse, run: rx.{first_edge} until {quiet[4]} }}
{quiet[1]}
{quiet[2]}

shifter bits {{
    frame: [data(8)],
    idle: {idle},
    start: rx.{first_edge},
    shift: step.tick,
    sample: rx at step.tick,
    {', '.join(coder)},
    burst, end: {quiet[3]}, end_follows,
    check_crc,
    crc_skip_bits: {8 * s['sync']},
}}
crc fcs {{ width: {width}, poly: {poly:#x}, check: {residue(width, poly, init):#x}, start: {'ones' if init else 'zeros'}, link: bits, restart: bits.done }}
export packets frames: bits -> host

test "receives a coded frame" {{
    attach coded_device(to_chip: rx, {args}) as dev
    dev.write({hx(payload)})
    expect frames.read_packet() == packet({hx(frame)}, error: 0)
}}

test "flags a frame with a flipped bit" {{
    attach coded_device(to_chip: rx, {args}, flip: {flip}) as dev
    dev.write({hx(payload)})
    expect frames.read_packet() == packet({hx(bad)}, error: 1)
}}
"""
