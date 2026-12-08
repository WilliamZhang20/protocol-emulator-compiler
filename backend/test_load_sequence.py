#!/usr/bin/env python3
"""Tests for the host load sequence (hardware/load_sequence.py, NAME.load.json).

1. Every PE-held register in the vector is loaded: all eight CRC registers
   (register 6, the CRC shape, is the one the FPGA package once skipped)
   and shifter registers 1-6; the shifter's holding register 7 never is.
2. Replayed into a model of the host interface (src/host_interface.v's
   CTRL/STATUS/parameter port), the sequence leaves the configuration store
   equal to the vector and the PE registers equal to the tile words, also
   when a second program is loaded over a first without a reset.
3. In nibble mode every CTRL write keeps CTRL[3].
4. The sequence from a program's mesh.json alone (KINDS, CFG_BITS: for
   contracts this compiler does not define, such as the RTL repo's
   translated switch-grid programs) equals the one from the contract.
5. With RTL_ROOT set: for every program the RTL repository committed in any
   experiments/grid_fabric/reorg/compiled*/ folder whose mesh.json gives
   CFG_BITS, the sequence writes exactly what the chip test's host
   (test/cocotb_tests/test_chip.py ChipPort.start) writes, derived here
   independently from src/mesh.v's kind() table.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware.architecture import config_bits
from hardware.edge_targets import edge_io_d
from hardware.architecture import verilog_params
from hardware.load_sequence import (CFG, CTL, CTRL, HOLD, NARROW, PARAM, STATUS, LOADED, CLEAR,
                                    load_sequence, load_sequence_from_interface, pe_held_cells,
                                    read_vector, replay)

C = edge_io_d()
LAY = C['layout']


def tile_word(cell, w):
    return LAY['cell_bits'] * cell + LAY['tile_lsb'] + 16 * w


class HostModel:
    """The host interface as far as loading goes: configuration bytes are
    accepted while held, hold+clear empties the store, the release loads
    the mesh (STATUS[7]) and clears the PE registers, the parameter port
    commits on its fourth byte (only once loaded)."""

    def __init__(self):
        self.ctrl, self.store, self.regs, self.loaded = HOLD, {}, {}, False
        self.param = [0, 0, 0, 0]

    def write(self, addr, value):
        if CFG <= addr < CTL:
            assert self.ctrl & HOLD, f'configuration write 0x{addr:04x} while not held'
            self.store[addr - CFG] = value
        elif addr == CTL + CTRL:
            if value & HOLD and value & CLEAR:
                self.store = {}
            if self.ctrl & HOLD and not value & HOLD:
                self.loaded, self.regs = True, {}
            if value & HOLD:
                self.loaded = False
            self.ctrl = value & ~CLEAR
        elif CTL + PARAM <= addr < CTL + PARAM + 4:
            self.param[addr - CTL - PARAM] = value
            if addr == CTL + PARAM + 3:
                assert self.loaded, 'parameter write before the mesh loaded'
                cell, reg, lo, hi = self.param
                self.regs[(cell, reg)] = lo | hi << 8
        else:
            raise AssertionError(f'unexpected write 0x{addr:04x}')

    def read(self, addr):
        assert addr == CTL + STATUS
        return LOADED if self.loaded else 0

    def vector(self):
        return sum(v << (8 * k) for k, v in self.store.items() if v)


def expected_regs(bits):
    out = {}
    for cell, (_, first, words) in pe_held_cells(C).items():
        for w in range(words):
            v = bits >> tile_word(cell, w) & 0xffff
            if v:
                out[(cell, first + w)] = v
    return out


def synthetic(seed):
    """A vector with every tile word of every PE-held cell nonzero
    (including the shifter words past register 6) plus routing bytes."""
    bits = 0
    for cell in pe_held_cells(C):
        for w in range(LAY['tile_bits'] // 16):
            bits |= ((seed * 7919 + cell * 31 + w) & 0xffff or 1) << tile_word(cell, w)
    for k in range(0, config_bits(C) // 8, 37):
        bits |= ((seed + k) & 0xff) << (8 * k)
    return bits & ((1 << config_bits(C)) - 1)


def test_registers():
    bits = synthetic(1)
    seq = load_sequence(C, bits)
    held = {(h['cell'], h['reg']): h['value'] for h in seq['pe_held']}
    crc = [c for c, (k, _, _) in pe_held_cells(C).items() if k == 'crc']
    shifters = [c for c, (k, _, _) in pe_held_cells(C).items() if k == 'shifter']
    assert crc and shifters, pe_held_cells(C)
    for cell in crc:
        assert sorted(r for c, r in held if c == cell) == list(range(8)), 'every CRC register, 6 included'
        assert held[(cell, 6)] == bits >> tile_word(cell, 6) & 0xffff
    for cell in shifters:
        assert sorted(r for c, r in held if c == cell) == list(range(1, 7)), 'shifter registers 1-6 only'
    assert held == expected_regs(bits)
    ops = seq['load']
    assert ops[0]['addr'] == CTL + CTRL and ops[0]['value'] == HOLD | CLEAR, 'hold and clear first'
    poll = next(i for i, s in enumerate(ops) if s['op'] == 'poll')
    assert all(not (CFG <= s['addr'] < CTL) for s in ops[poll:]), 'no configuration byte after the release'
    assert all(not (CTL + PARAM <= s.get('addr', 0) < CTL + PARAM + 4) for s in ops[:poll]), \
        'no parameter write before the mesh loaded'
    assert seq['run'] == [{'op': 'write', 'addr': CTL + CTRL, 'value': 1, 'what': 'run'}]


def test_replay_and_reload():
    host = HostModel()
    for seed in (1, 2):                    # the second load lands on the first, no reset
        bits = synthetic(seed)
        replay(load_sequence(C, bits), host.write, host.read)
        assert host.vector() == bits, f'configuration store differs after load {seed}'
        assert host.regs == expected_regs(bits), f'PE registers differ after load {seed}'
        assert host.ctrl == 0, 'loaded, not running'


def test_narrow():
    seq = load_sequence(C, synthetic(3), narrow=True)
    ctrl = [s for s in seq['load'] + seq['run'] if s.get('addr') == CTL + CTRL]
    assert ctrl and all(s['value'] & NARROW for s in ctrl)
    assert seq['load'][0].get('link') == 'nibble'


def test_from_interface():
    params = verilog_params(C)
    assert int(params['CFG_BITS']) == config_bits(C)
    for narrow in (False, True):
        interface = {'contract': C['name'], 'params': params, 'narrow': narrow}
        for seed in (7, 8):
            bits = synthetic(seed)
            assert load_sequence_from_interface(interface, bits) == load_sequence(C, bits, narrow)


def test_too_wide():
    try:
        load_sequence(C, 1 << config_bits(C))
    except ValueError:
        return
    raise AssertionError('a vector wider than the contract was accepted')


def chip_test_writes(rtl, bits):
    """What test_chip.py ChipPort.start writes (configuration bytes and
    parameter writes), from src/mesh.v's kind() table as that test reads it."""
    src = (rtl / 'src/mesh.v').read_text()
    body = re.search(r'function integer kind\(.*?endfunction', src, re.S).group(0)
    held = {}
    for cells, name in re.findall(r'^\s*([\d,\s]+):\s*kind = (\w+);', body, re.M):
        first = {'SHIFTER': 1, 'CRC': 0}.get(name)
        if first is not None:
            for c in cells.split(','):
                held[int(c)] = first
    cfg = [(CFG + b, bits >> (8 * b) & 0xff) for b in range((bits.bit_length() + 7) // 8) if bits >> (8 * b) & 0xff]
    params = []
    for cell, first in held.items():
        for w in range(8 if first == 0 else 6):
            word = bits >> (cell * 512 + 368 + 16 * w) & 0xffff
            if word:
                params.append((cell, first + w, word))
    return cfg, sorted(params)


def test_rtl_programs():
    rtl = os.environ.get('RTL_ROOT')
    if not rtl:
        print('  skip: RTL_ROOT not set (the RTL repository cross-check)')
        return
    rtl = Path(rtl)
    hexes = sorted((rtl / 'experiments/grid_fabric/reorg').glob('compiled*/*.hex'))
    checked = {}
    for path in hexes:
        mesh_path = Path(str(path)[:-len('.hex')] + '.mesh.json')
        mesh = json.loads(mesh_path.read_text())
        if 'CFG_BITS' not in mesh['params']:
            continue                     # an older contract (no CFG_BITS): not a chip program
        bits = read_vector(path)
        seq = load_sequence_from_interface(mesh, bits)
        if mesh['contract'] == C['name']:
            assert seq == load_sequence(C, bits, mesh.get('narrow', False)), f'{path.name}: contract path differs'
        cfg, params = chip_test_writes(rtl, bits)
        ours_cfg = [(s['addr'], s['value']) for s in seq['load'] if s['op'] == 'write' and CFG <= s['addr'] < CTL]
        ours_params = sorted((h['cell'], h['reg'], h['value']) for h in seq['pe_held'])
        assert ours_cfg == cfg, f'{path.parent.name}/{path.name}: configuration bytes differ from test_chip.py'
        assert ours_params == params, f'{path.parent.name}/{path.name}: PE-held writes differ from test_chip.py'
        checked[path.parent.name] = checked.get(path.parent.name, 0) + 1
    assert checked, f'no chip programs under {rtl}'
    print('  RTL programs, same writes as test_chip.py: ' + ', '.join(f'{d} {n}' for d, n in sorted(checked.items())))


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print(f'ok  {name}')
