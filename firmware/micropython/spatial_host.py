"""Load a compiled program into the protocol-emulator chip from a board's
microcontroller: replays NAME.load.json (the compiler's load sequence,
backend/hardware/load_sequence.py) over the chip's host link.

MicroPython and CPython both run this file (no f-strings with format specs,
no dataclasses, no typing). It knows the host link and nothing about cells:
which registers a program needs is the compiler's job, in the JSON.

The host link (RTL src/host_interface.v, project.v):
  ui[7:0]   data, stable while the strobe is high (nibble mode: ui[3:0];
            ui[7:4] are then the split pads' inputs, which this host does
            not drive)
  uio[4:2]  command  0 address low, 1 address high, 2 write (address + 1),
                     3 read (address + 1), 6 high nibble / read view
  uio[1]    strobe: a command on each rise, synchronized by the chip
  uo        the last read byte (nibble mode: uo[3:0], a command 6 with
            data 0 then shows the high half)
uio 0, 5, 6, 7 are the chip's protocol pads: the host never drives them.

The chip needs the strobe high for at least 4 of its clocks and low for 3
(test_chip.py STROBE_HIGH/STROBE_LOW) and a read's data 6 clocks after the
strobe (READ_WAIT); `Pins.wait_clocks` is where a board meets that.

Usage on a Tiny Tapeout demo board (see TTDemoBoardPins; untested on a
physical board, see firmware/README.md):

    import json, spatial_host
    seq = json.load(open('uart.mesh_3x5_edgeio_d.load.json'))
    link = spatial_host.bring_up_tt_demoboard('tt_um_protocol_emulator', 50000000)
    spatial_host.load(seq, link)
    spatial_host.run(seq, link)
"""

OP_ADDR_LO, OP_ADDR_HI, OP_WRITE, OP_READ, OP_NIBBLE = 0, 1, 2, 3, 6
STROBE_HIGH, STROBE_LOW, READ_WAIT = 4, 3, 6
UIO_HOST_MASK = 0b00011110          # uio[4:1]: command and strobe
FORMAT = 'spatial.load.v1'


class LoadError(Exception):
    pass


class Pins:
    """What a board provides. set_link drives the link pins (data on ui,
    nibble mode: data[3:0] on ui[3:0] only), read_out returns uo, and
    wait_clocks waits at least n chip clocks."""

    def set_link(self, data, op, strobe, narrow):
        raise NotImplementedError

    def read_out(self):
        raise NotImplementedError

    def wait_clocks(self, n):
        raise NotImplementedError


class HostLink:
    """The host's side of the link: commands, the address pointer it
    tracks (the chip increments it on every write and read), nibble mode."""

    def __init__(self, pins):
        self.pins = pins
        self.addr = None
        self.narrow = False

    def strobe(self, op, data):
        p = self.pins
        p.set_link(data, op, 0, self.narrow)       # data and command settle first
        p.set_link(data, op, 1, self.narrow)
        p.wait_clocks(STROBE_HIGH)
        p.set_link(data, op, 0, self.narrow)
        p.wait_clocks(STROBE_LOW)

    def command(self, op, data=0):
        if not 0 <= data <= 0xff:
            raise LoadError('command data %r is not a byte' % (data,))
        if self.narrow and data > 0xf:
            self.strobe(OP_NIBBLE, data >> 4)      # the high nibble first
            data &= 0xf
        self.strobe(op, data)

    def at(self, addr):
        if self.addr is None or self.addr >> 8 != addr >> 8:
            self.command(OP_ADDR_HI, addr >> 8)
        if self.addr != addr:
            self.command(OP_ADDR_LO, addr & 0xff)
        self.addr = addr

    def write(self, addr, value):
        self.at(addr)
        self.command(OP_WRITE, value & 0xff)
        self.addr = addr + 1

    def read(self, addr):
        self.at(addr)
        self.command(OP_READ)
        self.addr = addr + 1
        self.pins.wait_clocks(READ_WAIT)
        if not self.narrow:
            return self.pins.read_out() & 0xff
        lo = self.pins.read_out() & 0xf
        self.strobe(OP_NIBBLE, 0)                  # the read view's high half
        return (self.pins.read_out() & 0xf) << 4 | lo


def _replay(steps, link):
    for step in steps:
        op = step['op']
        if op == 'write':
            link.write(step['addr'], step['value'])
            if step.get('link') == 'nibble':
                link.narrow = True                 # this CTRL write set nibble mode
        elif op == 'poll':
            for _ in range(step['tries']):
                if link.read(step['addr']) & step['mask']:
                    break
            else:
                raise LoadError('0x%04x & 0x%02x never set (%s)'
                                % (step['addr'], step['mask'], step.get('what', 'poll')))
        else:
            raise LoadError('unknown load op %r' % (op,))


def check_format(seq):
    if seq.get('format') != FORMAT:
        raise LoadError('load sequence format %r; this host replays %s' % (seq.get('format'), FORMAT))


def load(seq, link):
    """Configure the chip (it ends held-free and stopped). Safe on a running
    chip: the sequence first holds the mesh and clears its configuration."""
    check_format(seq)
    _replay(seq['load'], link)


def run(seq, link):
    check_format(seq)
    _replay(seq['run'], link)


class TTDemoBoardPins(Pins):
    """The Tiny Tapeout demo board's RP2040 (ttboard SDK, tt-micropython-
    firmware): ui_in and uio[4:1] driven by the RP2040, uo_out read back.
    In nibble mode ui[7:4] keep `split_in` (the split pads' idle level)."""

    def __init__(self, tt, clock_hz, split_in=0xf):
        import time
        self.tt, self.split_in, self._time = tt, split_in & 0xf, time
        self.us_per_clock = 1000000.0 / clock_hz
        tt.uio_oe_pico.value = UIO_HOST_MASK       # the protocol pads stay inputs on the RP2040 side
        self._uio = 0

    def set_link(self, data, op, strobe, narrow):
        self.tt.ui_in.value = (self.split_in << 4 | data & 0xf) if narrow else data & 0xff
        self.tt.uio_in.value = (op & 7) << 2 | (strobe & 1) << 1

    def read_out(self):
        return self.tt.uo_out.value

    def wait_clocks(self, n):
        us = int(n * self.us_per_clock) + 1
        self._time.sleep_us(us)


def bring_up_tt_demoboard(project, clock_hz):
    """Select the project, clock it, reset it as test_chip.py does (ui 0,
    reset for 4 clocks, 2 clocks after), and return a HostLink."""
    from ttboard.demoboard import DemoBoard
    tt = DemoBoard.get()
    getattr(tt.shuttle, project).enable()
    tt.clock_project_PWM(clock_hz)
    pins = TTDemoBoardPins(tt, clock_hz)
    pins.set_link(0, 0, 0, False)
    tt.reset_project(True)
    pins.wait_clocks(4)
    tt.reset_project(False)
    pins.wait_clocks(2)
    return HostLink(pins)
