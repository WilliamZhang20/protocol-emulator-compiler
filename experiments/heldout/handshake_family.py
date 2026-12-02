"""Held-out protocol family 5: handshakes on open-drain wires (I2C-like).

Two roles:

- `target`: an I2C target at a random 7-bit address, either exact or
  answering an aligned range of 2 or 4 addresses (an address mask), driven
  by the reference controller `i2c_controller` (test/peers/i2c_controller.py)
  at a random SCL half period and SDA hold time. Each test is a random
  script of writes, reads and transactions to another address.
- `controller`: an I2C controller at a random SCL half period, against the
  reference target `i2c_target` (test/peers/i2c.py), optionally clock
  stretching. Generated in two forms: `helpers` (the bus conditions as
  helper functions, as a person writes it) and `inline` (the same program
  with every helper call written out), and `split` (each bus operation its
  own exported function of one transaction, sequenced by the host between
  calls), to separate compiler gaps from hardware ones.

The training programs are i2c.spt and i2c_target_rw.spt at one address and
one timing.
"""
import random

RESERVED = set(range(0x00, 0x08)) | set(range(0x78, 0x80))


def sample(rng):
    if rng.random() < 0.5:
        half = rng.choice([4, 6, 8, 12, 20, 40, 64])
        return {'role': 'target', 'span': rng.choice([1, 1, 2, 4]), 'half': half,
                'hold': rng.choice(sorted({1, 2, 3, half // 2, half - 1})), 'tests': rng.randint(2, 4)}
    return {'role': 'controller', 'form': rng.choice(['helpers', 'inline', 'split']),
            'half': rng.choice([8, 12, 20, 50, 125, 250]), 'stretch': rng.choice([0, 0, 40, 300]),
            'tests': rng.randint(1, 3)}


def name(s):
    if s['role'] == 'target':
        return f"i2ct_a{s['span']}_h{s['half']}_d{s['hold']}_t{s['tests']}"
    return f"i2cc_{s['form']}_h{s['half']}_s{s['stretch']}_t{s['tests']}"


def program(s, rng):
    return (target if s['role'] == 'target' else controller)(s, rng)


def h(xs):
    return '[' + ', '.join(f'0x{x:02X}' for x in xs) + ']'


def address(rng, span):
    while True:
        a = rng.randrange(0x08, 0x78) & ~(span - 1)
        if not RESERVED & set(range(a, a + span)):
            return a


def target(s, rng):
    span = s['span']
    base = address(rng, span)
    mask = 0xFE & ~((span - 1) << 1)
    others = [a for a in range(0x08, 0x78) if not base <= a < base + span]
    tests = []
    for t in range(s['tests']):
        kind = rng.choice(['write', 'read', 'read', 'regread', 'other'])
        a = base + rng.randrange(span)
        n = rng.randint(1, 4)
        data = [rng.randrange(256) for _ in range(n)]
        if kind == 'write':
            body = (f"    ctl.write({h([a << 1] + data)})\n"
                    f"    expect ctl.read({n + 1}) == {h([0] * (n + 1))}\n"
                    f"    expect data.read({n}) == {h(data)}\n")
        elif kind == 'read':
            body = (f"    reply.write({h(data)})\n"
                    f"    ctl.write({h([a << 1 | 1] + [0] * n)})\n"
                    f"    expect ctl.read({n + 1}) == {h([0] + data)}\n")
        elif kind == 'regread':
            reg = rng.randrange(256)
            body = (f"    reply.write({h(data)})\n"
                    f"    ctl.write({h([a << 1, reg])})\n"
                    f"    ctl.write({h([a << 1 | 1] + [0] * n)})\n"
                    f"    expect ctl.read({n + 3}) == {h([0, 0, 0] + data)}\n"
                    f"    expect data.read(1) == {h([reg])}\n")
        else:
            o = rng.choice(others)
            rw = rng.randrange(2)
            body = (f"    ctl.write({h([o << 1 | rw, rng.randrange(256)])})\n"
                    f"    expect ctl.read(1) == [0x01]\n"
                    # then a transaction it must answer: the bus state recovered
                    f"    ctl.write({h([a << 1, data[0]])})\n"
                    f"    expect ctl.read(2) == [0x00, 0x00]\n"
                    f"    expect data.read(1) == {h(data[:1])}\n")
        tests.append(f'test "{kind} {t}" {{\n'
                     f"    attach i2c_controller(scl: scl, sda: sda, half: {s['half']}, hold: {s['hold']}) as ctl\n"
                     + body + "}\n")
    return f"""// Held-out: {name(s)} (generated, heldout/handshake_family.py)
// I2C target answering 0x{base:02X}..0x{base + span - 1:02X}, both directions.
clock 50 MHz
const ADDRESS = 0x{base:02X}

pin scl: in
pin sda: open_drain = if ack.DRIVE {{ 0 }} else {{ tx.out }}

compare addressed on rx {{ value: ADDRESS << 1, mask: 0x{mask:02X} }}

machine bus {{
    state IDLE {{ on sda.fall && scl -> STARTED }}
    state STARTED {{
        on scl.fall -> ADDRESS
        on sda.rise && scl -> IDLE
    }}
    state ADDRESS {{
        on addressed.match -> SELECTED
        on addressed.mismatch -> IDLE
    }}
    state SELECTED {{
        on sda.fall && scl -> STARTED
        on sda.rise && scl -> IDLE
    }}
}}

reg rw on scl.rise = sda
reg start_stop = (sda.fall && scl) || (sda.rise && scl)
reg reading = (addressed.match && rw) || (reading && !start_stop)

machine ack {{
    state RELEASED {{
        on if bus.ADDRESS {{ addressed.match }} else {{ if bus.SELECTED {{ rx.word }} else {{ 0 }} }} -> WAIT
    }}
    state WAIT {{ on scl.fall -> DRIVE }}
    state DRIVE {{ on scl.fall -> RELEASED }}
}}

reg hold_rx = start_stop || reading
shifter rx {{
    frame: [data(8, msb_first)],
    start: if bus.STARTED {{ scl.fall }} else {{ if bus.SELECTED {{ if ack.DRIVE {{ scl.fall }} else {{ 0 }} }} else {{ 0 }} }},
    shift: scl.rise,
    sample: sda at scl.rise,
    abort: hold_rx,
}}

reg armed on scl.fall = reading
reg send = scl.fall && armed && reading
shifter tx {{
    frame: [data(8, msb_first), 1],
    idle: 1,
    start: send,
    shift: scl.fall,
}}

export stream data: rx -> host {{ gate {{ open: bus.SELECTED }} }}
export stream reply: host -> tx

""" + '\n'.join(tests)


CONTROLLER_HEAD = """clock 50 MHz
const HALF = {half} cycles

pin scl: open_drain = scl_drive
pin sda: open_drain = sda_bits.out

event byte_go, cond_go

reg scl_drive init 1 = if pattern.busy {{ pattern.out }} else {{ byte_clock.out || !rest_low }}
reg rest_low = if pattern.busy {{ !pattern.out }} else {{ rest_low }}
reg sda_start = byte_go || cond_go
reg sda_step = byte_clock.fall || cond_clock.tick
reg in_byte = sda_bits.busy && !pattern.busy
reg stretched = pattern.out && !scl

timer byte_clock {{ every: HALF, idle: 0, run: in_byte until sda_bits.done, hold: !scl }}
timer cond_clock {{ every: HALF, idle: 1, pulse, run: pattern.busy until pattern.done, hold: stretched }}

shifter sda_bits {{ idle: 1, start: sda_start, shift: sda_step }}
shifter pattern {{ start: cond_go, shift: cond_clock.tick }}
"""

CONDITIONS = {'start': ('[0, 0]', '[1, 0]'), 'restart': ('[1, 1, 0, 0]', '[0, 1, 1, 0]'),
              'stop': ('[0, 0, 1]', '[0, 1, 1]')}

HELPERS = """
fn condition(sda: bits, scl: bits) {
    sda_bits.set { frame: [data(len(sda))] }
    sda_bits.load(sda)
    pattern.set { frame: [data(len(scl))] }
    pattern.load(scl)
    fire cond_go
    wait pattern.done
    wait sda_bits.done
}

fn start() { condition(sda: [0, 0], scl: [1, 0]) }
fn restart() { condition(sda: [1, 1, 0, 0], scl: [0, 1, 1, 0]) }
fn stop() { condition(sda: [0, 0, 1], scl: [0, 1, 1]) }

fn byte(value: u8, ninth: bit) {
    sda_bits.set { frame: [data(8, msb_first), ninth], sample: sda at scl.rise }
    sda_bits.load(value)
    fire byte_go
    wait sda_bits.done
}

fn write(value: u8) {
    byte(value, ninth: 1)
    if sda_bits.post_bits & 1 == 1 {
        stop()
        fail "nack"
    }
}

fn read(last: bit) {
    byte(0xFF, ninth: last)
    reply sda_bits.received
}

export fn write_read(address: u7, payload: bytes, count: u8 in 1..=16) -> bytes {
    start()
    write(address << 1)
    for b in payload { write(b) }
    restart()
    write(address << 1 | 1)
    repeat count - 1 { read(last: 0) }
    read(last: 1)
    stop()
}
"""


def inline_condition(c, ind):
    sda, scl = CONDITIONS[c]
    n_sda, n_scl = sda.count(',') + 1, scl.count(',') + 1
    return '\n'.join(ind + line for line in [
        f"sda_bits.set {{ frame: [data({n_sda})] }}", f"sda_bits.load({sda})",
        f"pattern.set {{ frame: [data({n_scl})] }}", f"pattern.load({scl})",
        "fire cond_go", "wait pattern.done", "wait sda_bits.done"])


def inline_byte(value, ninth, ind):
    return '\n'.join(ind + line for line in [
        f"sda_bits.set {{ frame: [data(8, msb_first), {ninth}], sample: sda at scl.rise }}",
        f"sda_bits.load({value})", "fire byte_go", "wait sda_bits.done"])


def inline_write(value, ind):
    return (inline_byte(value, 1, ind) + f"\n{ind}if sda_bits.post_bits & 1 == 1 {{\n"
            + inline_condition('stop', ind + '    ') + f'\n{ind}    fail "nack"\n{ind}}}')


def inline_read(last, ind):
    return inline_byte('0xFF', last, ind) + f"\n{ind}reply sda_bits.received"


def inline_body():
    i, j = '    ', '        '
    # The read count as `more`, a list of count - 1 placeholder bytes (read
    # and acknowledged), then the last byte (NAKed): `repeat count - 1` is
    # not lowered, and a function cannot branch on its own arguments.
    return ("\nexport fn write_read(address: u7, payload: bytes, more: bytes) -> bytes {\n"
            + inline_condition('start', i) + '\n' + inline_write('address << 1', i) + '\n'
            + f"{i}for b in payload {{\n" + inline_write('b', j) + f"\n{i}}}\n"
            + inline_condition('restart', i) + '\n' + inline_write('address << 1 | 1', i) + '\n'
            + f"{i}for _ in more {{\n" + inline_read(0, j) + f"\n{i}}}\n"
            + inline_read(1, i) + '\n' + inline_condition('stop', i) + "\n}\n")


# Each bus operation is one transaction; between calls the controller holds
# SCL low (legal: the controller owns the clock). A loaded value is one byte
# (mesh.v's holding register), so a byte and its acknowledge bit are two
# transactions: `write` sends 8 bits, `ack` releases SDA for one bit and
# returns what the target drove (0 ACK, 1 NAK); `read` receives 8 bits with
# SDA released, `give_ack` / `give_nak` send the controller's ninth bit.
SPLIT = "\n".join(
    f"""export fn {c}() {{
    sda_bits.set {{ frame: [data({sda.count(',') + 1})] }}
    sda_bits.load({sda})
    pattern.set {{ frame: [data({scl.count(',') + 1})] }}
    pattern.load({scl})
    fire cond_go
    wait pattern.done
    wait sda_bits.done
}}
""" for c, (sda, scl) in CONDITIONS.items()) + "\n".join(
    f"""
export fn {fn}({arg}){ret} {{
    sda_bits.set {{ frame: [data({n}, msb_first)], sample: sda at scl.rise }}
    sda_bits.load({val})
    fire byte_go
    wait sda_bits.done{reply}
}}""" for fn, arg, ret, n, val, reply in [
        ('write', 'value: u8', '', 8, 'value', ''),
        ('ack', '', ' -> bytes', 1, '[1]', '\n    reply sda_bits.received'),
        ('read', '', ' -> bytes', 8, '0xFF', '\n    reply sda_bits.received'),
        ('give_ack', '', '', 1, '[0]', ''),
        ('give_nak', '', '', 1, '[1]', '')]) + "\n"


def split_test(a, target, ptr, count, regs, nack):
    """The write_read transaction as host-sequenced calls."""
    w = lambda v, ackv=0: [f"    write(0x{v:02X})", f"    expect ack() == [0x{ackv:02X}]"]
    if nack:
        return '\n'.join(["    start()"] + w(target << 1, 1) + ["    stop()"]) + '\n'
    lines = ["    start()"] + w(a << 1) + w(ptr) + ["    restart()"] + w(a << 1 | 1)
    for i, v in enumerate(regs[ptr:ptr + count]):
        lines += [f"    expect read() == [0x{v:02X}]", "    give_nak()" if i == count - 1 else "    give_ack()"]
    lines += ["    stop()", f"    expect dev.read(1) == [0x{ptr:02X}]"]
    return '\n'.join(lines) + '\n'


def controller(s, rng):
    tests = []
    for t in range(s['tests']):
        a = address(rng, 1)
        regs = [rng.randrange(256) for _ in range(rng.randint(2, 6))]
        ptr = rng.randrange(len(regs) - 1)
        count = rng.randint(1, len(regs) - ptr)
        st = f", stretch: {s['stretch']} cycles" if s['stretch'] else ''
        n_arg = (lambda n: h([0] * (n - 1))) if s['form'] == 'inline' else str
        nack = rng.random() < 0.3
        wrong = (a + 1) % 0x70 + 0x08
        if s['form'] == 'split':
            body = split_test(a, wrong, ptr, count, regs, nack)
        elif nack:
            body = (f"    expect write_read(0x{wrong:02X}, [0x00], {n_arg(1)}) fails \"nack\"\n")
        else:
            body = (f"    expect write_read(0x{a:02X}, [0x{ptr:02X}], {n_arg(count)}) == {h(regs[ptr:ptr + count])}\n"
                    f"    expect dev.read(1) == [0x{ptr:02X}]\n")
        tests.append(f'test "register read {t}" {{\n'
                     f"    attach i2c_target(scl: scl, sda: sda, address: 0x{a:02X}, registers: {h(regs)}{st}) as dev\n"
                     + body + "}\n")
    body = {'helpers': HELPERS, 'inline': None, 'split': SPLIT}[s['form']] or inline_body()
    return (f"// Held-out: {name(s)} (generated, heldout/handshake_family.py)\n"
            + CONTROLLER_HEAD.format(half=s['half']) + body + '\n' + '\n'.join(tests))
