"""Held-out family 3: two protocols on one chip. A combination of async
serial links (each TX, RX or full duplex, its own pins and bit time) and
an SPI controller, in one program, each part tested against its own
reference peer. What a combination runs out of first (shifters, timers,
host streams, routing) is the evidence for what a blank cell (A3G cells
0 and 8) should become.

A spec: {'parts': [{'kind': 'serial', 'dir': 'tx'|'rx'|'full', 'bit': N,
'bits': 8, 'parity': 'none'}, {'kind': 'spi', 'mode': M, 'half': H}, ...]}.
"""
import random


def sample(rng):
    parts = []
    for _ in range(rng.choice([2, 2, 3])):
        if rng.random() < 0.7 or any(p['kind'] == 'spi' for p in parts):
            parts.append({'kind': 'serial', 'dir': rng.choice(['tx', 'rx', 'full']),
                          'bit': rng.choice([16, 23, 37, 64]), 'bits': 8, 'parity': rng.choice(['none', 'even'])})
        else:
            parts.append({'kind': 'spi', 'mode': rng.choice([0, 1]), 'half': rng.choice([5, 8])})
    return {'parts': parts}


def name(s):
    tag = lambda p: (f"s{p['dir']}{p['bit']}" if p['kind'] == 'serial' else f"spi{p['mode']}h{p['half']}")
    return 'combo_' + '_'.join(tag(p) for p in s['parts'])


def serial(p, i, rng):
    q = f'u{i}_'
    par = '' if p['parity'] == 'none' else f" {p['parity']},"
    frame = f"[0, data({p['bits']}, lsb_first),{par} 1]"
    dec, tests = [f"const {q}BIT = {p['bit']} cycles", f"const {q}MID = {p['bit'] // 2} cycles"], []
    peer_args = f"bit: {q}BIT, bits: {p['bits']}, parity: \"{p['parity']}\""
    if p['dir'] in ('tx', 'full'):
        dec += [f"pin {q}tx: out = {q}sender.out",
                f"timer {q}tx_bit {{ every: {q}BIT, first: {q}BIT, pulse, run: {q}sender.busy until {q}sender.done }}",
                f"shifter {q}sender {{ frame: {frame}, idle: 1, shift: {q}tx_bit.tick }}",
                f"export stream {q}send: host -> {q}sender"]
    if p['dir'] in ('rx', 'full'):
        dec += [f"pin {q}rx: in",
                f"timer {q}rx_bit {{ every: {q}BIT, first: {q}MID, pulse, run: {q}rx.fall until {q}receiver.done }}",
                f"shifter {q}receiver {{ frame: {frame}, start: {q}rx.fall, shift: {q}rx_bit.tick, sample: {q}rx at {q}rx_bit.tick }}",
                f"export stream {q}recv: {q}receiver -> host"]
    a = [rng.randrange(256) for _ in range(2)]
    hx = lambda xs: '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'
    if p['dir'] == 'tx':
        tests.append(f'test "{q} sends" {{\n    attach serial_device(from_chip: {q}tx, to_chip: {q}tx, {peer_args}) as {q}dev\n'
                     f'    {q}send.write({hx(a)})\n    expect {q}dev.read(2) == {hx(a)}\n}}')
    elif p['dir'] == 'rx':
        tests.append(f'test "{q} receives" {{\n    attach serial_device(from_chip: {q}rx, to_chip: {q}rx, {peer_args}) as {q}dev\n'
                     f'    {q}dev.write({hx(a)})\n    expect {q}recv.read(2) == {hx(a)}\n}}')
    else:
        tests.append(f'test "{q} both ways" {{\n    attach serial_device(from_chip: {q}tx, to_chip: {q}rx, {peer_args}) as {q}dev\n'
                     f'    {q}send.write({hx(a)})\n    expect {q}dev.read(2) == {hx(a)}\n'
                     f'    {q}dev.write({hx(a[::-1])})\n    expect {q}recv.read(2) == {hx(a[::-1])}\n}}')
    # The same traffic, for a test of every port at once (armed writes first).
    b = [rng.randrange(256) for _ in range(4)]
    to = {'tx': 'tx', 'rx': 'rx', 'full': 'rx'}[p['dir']]
    frm = {'tx': 'tx', 'rx': 'rx', 'full': 'tx'}[p['dir']]
    together = ([f"    attach serial_device(from_chip: {q}{frm}, to_chip: {q}{to}, {peer_args}) as {q}dev"],
                ([f"    {q}send.write({hx(b)})"] if p['dir'] != 'rx' else []) +
                ([f"    {q}dev.write({hx(b[::-1])})"] if p['dir'] != 'tx' else []),
                ([f"    expect {q}dev.read(4) == {hx(b)}"] if p['dir'] != 'rx' else []) +
                ([f"    expect {q}recv.read(4) == {hx(b[::-1])}"] if p['dir'] != 'tx' else []))
    return dec, tests, together


def spi(p, rng):
    from spi_family import program
    text = program({'mode': p['mode'], 'half': p['half'], 'n': 2}, rng)
    body = text.split('clock 50 MHz\n', 1)[1]
    dec, test = body.split('\ntest ', 1)
    return [dec.strip()], ['test ' + test.strip()]


def program(s, rng):
    decs, tests, every = [], [], []
    for i, p in enumerate(s['parts']):
        if p['kind'] == 'serial':
            d, t, tog = serial(p, i, rng)
            every.append(tog)
        else:
            d, t = spi(p, rng)
        decs += d; tests += t
    if len(every) > 1:
        # every serial port moving at once: the transmit and receive paths concurrently
        tests.append('test "every port at once" {\n' + '\n'.join(
            sum((a for a, _, _ in every), []) + sum((w for _, w, _ in every), []) + sum((e for _, _, e in every), []))
            + '\n}')
    return (f"// Held-out: {name(s)} (generated, heldout/combo_family.py)\nclock 50 MHz\n\n" +
            '\n'.join(decs) + '\n\n' + '\n\n'.join(tests) + '\n')
