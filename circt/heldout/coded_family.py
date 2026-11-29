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
    code = rng.choice(['nrz', 'nrzi', 'manchester'])
    return {'code': code, 'stuff': 0 if code == 'manchester' else rng.choice([0, 5, 6]),
            'crc': rng.choice(sorted(CRCS)), 'bit': rng.choice([4, 6, 8, 16, 34]),
            'sync': rng.choice([1, 2]), 'length': rng.randint(1, 6)}


def name(s):
    return f"coded_{s['code']}{s['stuff'] or ''}_{s['crc']}_b{s['bit']}_s{s['sync']}l{s['length']}"


def program(s, rng):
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
