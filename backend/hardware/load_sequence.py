"""The host's load sequence for a compiled program (NAME.load.json).

Every host that loads a program into the chip writes the same thing: the
configuration bytes, then the PE-held registers over the parameter port.
That sequence used to be re-derived by hand in each host (the RTL repo's
test_chip.py, the FPGA package's program builder, the board firmware), and
the copies drifted. The FPGA package wrote only CRC registers 0-5, so the
CRC shape (register 6) kept its reset value and USB's CRC was wrong on the
board, while the simulated chip, whose host wrote all eight, passed.

This module emits the sequence once, as primitive host-link operations, so
a host is a replayer that knows two operations and nothing about cells:

  {"op": "write", "addr": A, "value": V}       one host write (command 2)
  {"op": "poll", "addr": A, "mask": M, "tries": N}
                                               read A until (value & M) != 0,
                                               at most N reads, else fail

The host map is the chip's (RTL src/host_interface.v):

  0x1000 + k   configuration byte k (accepted while CTRL.hold is set)
  0x2000       CTRL: [0] run, [1] hold (reset 1), [2] with hold: clear the
               configuration store, [3] nibble mode
  0x2001       STATUS: [7] the mesh has loaded its configuration
  0x2018-1B    parameter port: cell, register, value low, value high (the
               write to 0x201B writes the register)

PE-held registers (RTL mesh.v kind(): shifter and CRC cells) live in the
tile field of the vector, word w at cell * cell_bits + tile_lsb + 16 w,
and only take effect when written over the parameter port after the mesh
has loaded (the release clears them, so zero words need no write):

  shifter: words 0-5 are registers 1-6 (frame .. coder2). Register 7 is the
           holding register (a host-fed byte): never part of a load.
  crc:     words 0-7 are registers 0-7 (poly, check, lines, shape, gates).
"""

CFG = 0x1000
CTL = 0x2000
CTRL, STATUS = 0x00, 0x01
PARAM = 0x18                     # cell, register, low, high
RUN, HOLD, CLEAR, NARROW = 0x01, 0x02, 0x04, 0x08
LOADED = 0x80
LOAD_POLLS = 16                  # test_chip.py: 16 status reads
FORMAT = 'spatial.load.v1'

# kind -> (first register, number of tile words); see the module docstring
PE_HELD = {'shifter': (1, 6), 'crc': (0, 8)}


def pe_held_cells(contract):
    """{cell: (kind, first register, words)} for the grid's PE-held cells."""
    n = contract['rows'] * contract['cols']
    return {i: (c['kind'], *PE_HELD[c['kind']])
            for i, c in enumerate(contract['cells'][:n]) if c['kind'] in PE_HELD}


def _write(addr, value, what=None):
    step = {'op': 'write', 'addr': addr, 'value': value & 0xff}
    if what:
        step['what'] = what
    return step


def param_writes(cell, reg, value, what=None):
    """One parameter-port write: four host writes, the last one commits."""
    return [_write(CTL + PARAM, cell, what),
            _write(CTL + PARAM + 1, reg),
            _write(CTL + PARAM + 2, value & 0xff),
            _write(CTL + PARAM + 3, value >> 8 & 0xff)]


def load_sequence(contract, bits, narrow=False):
    """The load as a JSON-ready dict: 'load' leaves the mesh configured and
    stopped (hold and run clear); 'run' starts it. Safe on a running chip:
    the first write holds the mesh and clears the old configuration, so a
    runtime reload does not need a reset."""
    from hardware.architecture import config_bits

    lay = contract['layout']
    nbits = config_bits(contract)
    if bits >> nbits:
        raise ValueError(f'configuration vector is wider than the contract ({nbits} bits)')
    mode = NARROW if narrow else 0       # every CTRL write keeps nibble mode
    load = [dict(_write(CTL + CTRL, mode | HOLD | CLEAR, 'hold the mesh and clear its configuration'),
                 **({'link': 'nibble'} if narrow else {}))]
    first = True
    for k in range((nbits + 7) // 8):
        byte = bits >> (8 * k) & 0xff
        if byte:
            load.append(_write(CFG + k, byte, 'configuration bytes (zero bytes skipped)' if first else None))
            first = False
    load.append(_write(CTL + CTRL, mode, 'release the hold: the mesh loads its tiles'))
    load.append({'op': 'poll', 'addr': CTL + STATUS, 'mask': LOADED, 'tries': LOAD_POLLS,
                 'what': 'wait until the mesh reports loaded'})
    held = []
    for cell, (kind, first_reg, words) in sorted(pe_held_cells(contract).items()):
        base = cell * lay['cell_bits'] + lay['tile_lsb']
        for w in range(words):
            value = bits >> (base + 16 * w) & 0xffff
            if value:
                reg = first_reg + w
                held.append({'cell': cell, 'kind': kind, 'reg': reg, 'value': value})
                load += param_writes(cell, reg, value, what=f'{kind} cell {cell} register {reg} = 0x{value:04x}')
    return {'format': FORMAT, 'contract': contract['name'], 'narrow': bool(narrow),
            'config_bits': nbits, 'pe_held': held, 'load': load,
            'run': [_write(CTL + CTRL, mode | RUN, 'run')]}


def replay(seq, write, read):
    """Reference replayer (what every host does): `write(addr, value)` and
    `read(addr) -> int` are the host link's operations. Raises RuntimeError
    if the mesh never reports loaded. Switching the link to nibble mode
    after a step marked 'link' is the caller's write()'s concern."""
    for step in seq['load']:
        if step['op'] == 'write':
            write(step['addr'], step['value'])
        elif step['op'] == 'poll':
            for _ in range(step['tries']):
                if read(step['addr']) & step['mask']:
                    break
            else:
                raise RuntimeError(f'poll 0x{step["addr"]:04x} & 0x{step["mask"]:02x} never set')
        else:
            raise ValueError(f'unknown load op {step["op"]!r}')
