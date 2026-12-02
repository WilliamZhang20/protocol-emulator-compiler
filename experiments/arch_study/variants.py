"""The switch variants of the A3H study (README.md)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sys as _target_sys
import pathlib as _target_path
_target_sys.path.insert(0, str(_target_path.Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
from hardware.architecture import make_contract, PAD_TO_SAMPLE
from groups_rrg import GroupsRRG

A3H = next(c for c in logic_meshes() if c['name'] == 'mesh_3x5_A3H')
#  logical grid (cell index):   0  1 |  2  3 |  4        A3H kinds:  S L | I L | T
#                               5  6 |  7  8 |  9                    S C | S T | I
#                              10 11 | 12 13 | 14                    T T | L T | T
RECT = [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9], [10, 11], [12, 13], [14]]
CORNER = [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9], [5, 6, 10, 11], [12, 13], [14]]
WINDOWS = [[0, 1, 5, 6], [1, 2, 6, 7], [2, 3, 7, 8], [3, 4, 8, 9], [5, 6, 10, 11], [6, 7, 11, 12], [7, 8, 12, 13], [8, 9, 13, 14]]
TIERED = [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9], [5, 6, 10, 11], [7, 8, 12, 13], [9, 14]]


def relabel(swaps, name):
    """A3H with cell kinds exchanged in the logical grid (which tile hangs
    off which group's selectors). The placer ignores the logical grid, so
    this moves no hardware: the same tiles, wired to other muxes."""
    kinds = [c['kind'] for c in A3H['cells']]
    for a, b in swaps:
        kinds[a], kinds[b] = kinds[b], kinds[a]
    c = make_contract(3, 5, kinds, [1] * 15, A3H['word_port']['cell'], name, actor=True, merged_tc=True,
                      group=dict(A3H['layout']['group']))
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = dict(A3H['host'])
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return c


def variants():
    v = {}
    v['A3H'] = GroupsRRG(A3H, RECT, 3, 1, name='A3H')
    # Corner switches: 5 and 6 belong to both S0 and S3'. Auto adjacency
    # gives S0 and S3' no wires of their own (no cell of one is next to a
    # cell only in the other): cells 5, 6 bridge them.
    v['corner'] = GroupsRRG(A3H, CORNER, 3, 1, name='corner')
    # ... and with T wires each way between S0 and S3' as well.
    c = GroupsRRG(A3H, CORNER, 3, 1, name='tmp')
    w = dict(c.adj); w[(0, 3)] = 'south'; w[(3, 0)] = 'north'
    v['corner+v'] = GroupsRRG(A3H, CORNER, 3, 1, wires=w, name='corner+v')
    # Smaller changes to the bottom row (S3-S5: two half groups and a
    # one-cell group).
    v['row2_10-11|12-14'] = GroupsRRG(A3H, [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9], [10, 11], [12, 13, 14]], 3, 1,
                                      name='row2_10-11|12-14')
    v['col4_4-9-14'] = GroupsRRG(A3H, [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9, 14], [10, 11], [12, 13]], 3, 1,
                                 name='col4_4-9-14')
    v['A3H_T4'] = GroupsRRG(A3H, RECT, 4, 1, name='A3H_T4')
    # Every switch two rows tall, the lower tier pulled up a row: rows 0-1
    # and rows 1-2 under their own switches, every row-1 cell under two, no
    # switch over row 2 alone.
    v['tiered'] = GroupsRRG(A3H, TIERED, 3, 1, name='tiered')
    v['tiered_T2'] = GroupsRRG(A3H, TIERED, 2, 1, name='tiered_T2')
    # Every 2 x 2 window of cells has a switch (eight, overlapping): an
    # interior cell sits under up to four.
    v['windows'] = GroupsRRG(A3H, WINDOWS, 3, 1, name='windows')
    v['windows_T2'] = GroupsRRG(A3H, WINDOWS, 2, 1, name='windows_T2')
    v['windows_T1'] = GroupsRRG(A3H, WINDOWS, 1, 1, name='windows_T1')
    # Zero-hardware relabels: an io cell into G0 (where two of the three
    # shifters are), the logic cell it displaces to the io cell's place.
    v['io1_1-9'] = GroupsRRG(relabel([(1, 9)], 'io1_1-9'), RECT, 3, 1, name='io1_1-9')
    v['io1_1-2'] = GroupsRRG(relabel([(1, 2)], 'io1_1-2'), RECT, 3, 1, name='io1_1-2')
    return v


if __name__ == '__main__':
    import json
    for k, r in variants().items():
        s = r.summary()
        print(k, json.dumps({x: s[x] for x in ('wires', 'sink_widths', 'wire_widths', 'loop_free')}), s['adjacency'] if k.startswith('corner') else '')
