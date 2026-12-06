"""Edge-io experiment contracts (RTL branch exp/edge-io, src/edge_io.v):
candidate 4 with its two io cells (8, 11) moved to two io units at the
edge. Revision A leaves cells 8 and 11 empty; revision B puts timers there.

Every contract states its chip pins ('chip_pins'; 'pins' is the logical pin count): 'bidir' pads 0-3 (uio 0, 5, 6, 7)
and 'split' pads 4 .. 4 + split - 1, each an input pin (ui[k]) and a
separate push-pull output pin (uo[k]) sharing one pad number: the host
link's nibble mode (R1) frees ui[7:4] and uo[7:4]. Revisions C and D add
the four split pads and a third io unit to A and B (the study's ablation:
3 units suffice; a fourth adds nothing).
"""
from hardware.architecture import make_contract, PAD_TO_SAMPLE

WINDOWS = [[0, 1, 5, 6], [1, 2, 6, 7], [2, 3, 7, 8], [3, 4, 8, 9],
           [5, 6, 10, 11], [6, 7, 11, 12], [7, 8, 12, 13], [8, 9, 13, 14]]
CANDIDATE4 = ['logic', 'logic', 'logic', 'timer', 'timer',
              'timer', 'crc', 'shifter', 'io', 'shifter',
              'shifter', 'io', 'timer', 'shifter', 'timer']


def _finish(c):
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = {'held_status': True}
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return c


def _contract(kinds, name, edge_io, split=0):
    c = _finish(make_contract(3, 5, kinds, [1] * 15, 6, name, actor=True, merged_tc=True,
                              group={'w': 2, 'h': 2, 'T': 2, 'split': 1, 'overlap': True, 'cells': WINDOWS},
                              edge_io=edge_io))
    c['chip_pins'] = {'bidir': 4, 'split': split}
    return c


def candidate4():
    """The line (RTL baseline/c4-3x5): io cells in the grid."""
    return _contract(CANDIDATE4, 'mesh_3x5_sh4tc5_win', 0)


def edge_io_a():
    """Revision A: the io functions at the edge, cells 8 and 11 empty."""
    return _contract([k if k != 'io' else 'none' for k in CANDIDATE4], 'mesh_3x5_edgeio_a', 2)


def edge_io_b():
    """Revision B: revision A with timers in cells 8 and 11."""
    return _contract([k if k != 'io' else 'timer' for k in CANDIDATE4], 'mesh_3x5_edgeio_b', 2)


def edge_io_c():
    """Revision C: revision A with 12 chip pins (4 split pads) and 3 io units."""
    return _contract([k if k != 'io' else 'none' for k in CANDIDATE4], 'mesh_3x5_edgeio_c', 3, split=4)


def edge_io_d():
    """Revision D: revision C with timers in cells 8 and 11 (C + B's change)."""
    return _contract([k if k != 'io' else 'timer' for k in CANDIDATE4], 'mesh_3x5_edgeio_d', 3, split=4)


def edge_contracts():
    return [candidate4(), edge_io_a(), edge_io_b(), edge_io_c(), edge_io_d()]
