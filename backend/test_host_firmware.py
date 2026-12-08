#!/usr/bin/env python3
"""Tests for the board host (firmware/micropython/spatial_host.py).

1. Replaying NAME.load.json through the firmware's HostLink into a
   pin-level model of the chip's host link (src/host_interface.v: a command
   on each strobe rise, the address pointer, nibble mode's high nibble and
   read view) leaves the configuration store equal to the vector and the PE
   registers equal to the tile words, in byte and in nibble mode, also when
   reloading over a running program.
2. The pins obey the link's rules: data and command stable while the strobe
   is high, the strobe high for 4 chip clocks and low for 3 at least.
3. The Tiny Tapeout demo board adapter (against a stand-in for the ttboard
   SDK): the RP2040 drives only uio[4:1], nibble mode leaves ui[7:4] at the
   split pads' idle level, and bring-up resets the project as test_chip.py.
4. A wrong format or a chip that never reports loaded is refused.
"""
import json
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'firmware/micropython'))
import spatial_host as fw
from hardware.load_sequence import NARROW, CTL, CTRL, load_sequence
from test_load_sequence import C, HostModel, expected_regs, synthetic


class ChipLinkPins(fw.Pins):
    """The chip's side of the pins, decoding commands like host_interface.v."""

    def __init__(self, chip):
        self.chip, self.addr, self.hi, self.view_hi = chip, 0, 0, False
        self.read_data, self.state, self.clocks_in_state = 0, (0, 0, 0), 0
        self.strobes = 0

    def narrow(self):
        return bool(self.chip.ctrl & NARROW)

    def set_link(self, data, op, strobe, narrow):
        prev_data, prev_op, prev_strobe = self.state
        if prev_strobe and (data, op) != (prev_data, prev_op):
            raise AssertionError('data or command changed while the strobe was high')
        if strobe != prev_strobe:
            need = fw.STROBE_HIGH if prev_strobe else fw.STROBE_LOW
            if self.strobes and self.clocks_in_state < need:
                raise AssertionError('strobe %s for %d clocks, needs %d'
                                     % ('high' if prev_strobe else 'low', self.clocks_in_state, need))
            self.clocks_in_state = 0
        self.state = (data, op, strobe)
        if strobe and not prev_strobe:
            self.strobes += 1
            self.command(op, data)

    def command(self, op, data):
        if self.narrow():
            data = self.hi << 4 | data & 0xf
        self.hi = data & 0xf if op == fw.OP_NIBBLE else 0
        self.view_hi = op == fw.OP_NIBBLE
        if op == fw.OP_ADDR_LO:
            self.addr = self.addr & 0xff00 | data
        elif op == fw.OP_ADDR_HI:
            self.addr = self.addr & 0x00ff | data << 8
        elif op == fw.OP_WRITE:
            self.chip.write(self.addr, data)
            self.addr += 1
        elif op == fw.OP_READ:
            self.read_data = self.chip.read(self.addr)
            self.addr += 1
        elif op != fw.OP_NIBBLE:
            raise AssertionError('unexpected command %d during a load' % op)

    def read_out(self):
        if not self.narrow():
            return self.read_data
        return self.read_data >> 4 if self.view_hi else self.read_data & 0xf

    def wait_clocks(self, n):
        self.clocks_in_state += n


def test_replay(narrow):
    chip = HostModel()
    pins = ChipLinkPins(chip)
    link = fw.HostLink(pins)
    for seed in (4, 5):
        bits = synthetic(seed)
        seq = json.loads(json.dumps(load_sequence(C, bits, narrow=narrow)))   # as the board reads it
        fw.load(seq, link)
        assert chip.vector() == bits, 'configuration store differs'
        assert chip.regs == expected_regs(bits), 'PE registers differ'
        assert link.narrow == narrow and pins.narrow() == narrow
        fw.run(seq, link)
        assert chip.ctrl & 1, 'run did not set CTRL.run'
    return pins.strobes


def test_refusals():
    link = fw.HostLink(ChipLinkPins(HostModel()))
    try:
        fw.load({'format': 'other'}, link)
        raise AssertionError('a wrong format was accepted')
    except fw.LoadError:
        pass
    seq = load_sequence(C, synthetic(6))

    class NeverLoaded(HostModel):
        def read(self, addr):
            return 0
    try:
        fw.load(seq, fw.HostLink(ChipLinkPins(NeverLoaded())))
        raise AssertionError('a chip that never loaded was accepted')
    except fw.LoadError:
        pass


class _Port:
    def __init__(self, log, name):
        self.__dict__.update(_log=log, _name=name, value=0)

    def __setattr__(self, key, value):
        self.__dict__[key] = value
        if key == 'value':
            self._log.append((self._name, value))


def test_tt_demoboard():
    log = []

    class Board:
        def __init__(self):
            self.ui_in, self.uio_in = _Port(log, 'ui_in'), _Port(log, 'uio_in')
            self.uio_oe_pico, self.uo_out = _Port(log, 'uio_oe_pico'), _Port(log, 'uo_out')
            self.shuttle = types.SimpleNamespace(tt_um_protocol_emulator=types.SimpleNamespace(
                enable=lambda: log.append(('enable', 1))))

        def clock_project_PWM(self, hz):
            log.append(('clock', hz))

        def reset_project(self, held):
            log.append(('reset', held))

    board = Board()
    sdk = types.ModuleType('ttboard.demoboard')
    sdk.DemoBoard = types.SimpleNamespace(get=lambda: board)
    sys.modules['ttboard'] = types.ModuleType('ttboard')
    sys.modules['ttboard.demoboard'] = sdk
    fake_time = types.SimpleNamespace(sleep_us=lambda us: log.append(('sleep_us', us)))
    sys.modules['time'], real_time = fake_time, sys.modules.get('time')
    try:
        link = fw.bring_up_tt_demoboard('tt_um_protocol_emulator', 50000000)
    finally:
        sys.modules['time'] = real_time
    names = [e[0] for e in log]
    assert names.index('enable') < names.index('clock') < names.index('reset')
    assert ('uio_oe_pico', fw.UIO_HOST_MASK) in log and fw.UIO_HOST_MASK == 0b00011110
    assert [e for e in log if e[0] == 'reset'] == [('reset', True), ('reset', False)]
    assert all(v & ~fw.UIO_HOST_MASK == 0 for n, v in log if n == 'uio_in'), 'drove a protocol pad'
    pins = link.pins
    pins._time = types.SimpleNamespace(sleep_us=lambda us: None)
    log.clear()
    pins.set_link(0x5, 2, 1, narrow=True)
    assert ('ui_in', 0xf5) in log, 'nibble mode must keep ui[7:4] at the split pads\' idle level'
    pins.set_link(0xa5, 3, 0, narrow=False)
    assert ('ui_in', 0xa5) in log and ('uio_in', 3 << 2) in log


if __name__ == '__main__':
    print('ok  replay, byte mode (%d strobes)' % test_replay(False))
    print('ok  replay, nibble mode (%d strobes)' % test_replay(True))
    test_refusals()
    print('ok  refusals')
    test_tt_demoboard()
    print('ok  tt demoboard adapter')
