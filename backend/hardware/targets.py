"""The window-switch ASIC contract targeted by the production compiler."""
from hardware.architecture import make_contract, PAD_TO_SAMPLE


def window_asic():
    kinds = ['shifter', 'logic', 'io', 'logic', 'timer',
             'shifter', 'crc', 'shifter', 'timer', 'io',
             'timer', 'timer', 'logic', 'timer', 'timer']
    windows = [[0, 1, 5, 6], [1, 2, 6, 7], [2, 3, 7, 8], [3, 4, 8, 9],
               [5, 6, 10, 11], [6, 7, 11, 12], [7, 8, 12, 13], [8, 9, 13, 14]]
    c = make_contract(3, 5, kinds, [1] * 15, 6, 'mesh_3x5_A3H_win',
                      actor=True, merged_tc=True,
                      group={'w': 2, 'h': 2, 'T': 2, 'split': 1,
                             'overlap': True, 'cells': windows})
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = {'held_status': True}
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return c


def logic_meshes():
    """Production and controlled experimental window-switch ASIC targets."""
    current = window_asic()
    current_kinds = ['logic', 'logic', 'logic', 'logic', 'timer',
                     'timer', 'crc', 'shifter', 'io', 'shifter',
                     'shifter', 'io', 'timer', 'shifter', 'timer']
    c = make_contract(3, 5, current_kinds, [1] * 15, 6, 'mesh_3x5_sh4tc4lg4_win',
                      actor=True, merged_tc=True,
                      group={'w': 2, 'h': 2, 'T': 2, 'split': 1,
                             'overlap': True,
                             'cells': [[0, 1, 5, 6], [1, 2, 6, 7],
                                       [2, 3, 7, 8], [3, 4, 8, 9],
                                       [5, 6, 10, 11], [6, 7, 11, 12],
                                       [7, 8, 12, 13], [8, 9, 13, 14]]})
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = {'held_status': True}
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    # Same resource multiset as candidate 4, arranged as Anneal0-LR with
    # timer cell 2 rebalanced to a shifter. This is a placement/coverage
    # experiment only; the matched RTL/PNR trial decides whether to promote.
    anneal0_lr_kinds = ['io', 'timer', 'shifter', 'timer', 'timer',
                        'shifter', 'shifter', 'crc', 'logic', 'logic',
                        'timer', 'io', 'shifter', 'timer', 'logic']
    anneal0 = make_contract(
        3, 5, anneal0_lr_kinds, [1] * 15, 7,
        'mesh_3x5_anneal0_lr_sh4tc5_win', actor=True, merged_tc=True,
        group={'w': 2, 'h': 2, 'T': 2, 'split': 1,
               'overlap': True,
               'cells': [[0, 1, 5, 6], [1, 2, 6, 7],
                         [2, 3, 7, 8], [3, 4, 8, 9],
                         [5, 6, 10, 11], [6, 7, 11, 12],
                         [7, 8, 12, 13], [8, 9, 13, 14]]})
    anneal0['latency'] = dict(anneal0['latency'], pad_to_sample=PAD_TO_SAMPLE)
    anneal0['host'] = {'held_status': True}
    anneal0['layout'] = dict(anneal0['layout'],
                             actor=dict(anneal0['layout']['actor'], registered=True))
    return [current, c, anneal0]


def candidate4_3x6_abi():
    """Candidate-4's protocol-agnostic 18-PE experiment, with endpoint ABI fixed.

    All four shifters remain in cells 0..14 for the existing 4-bit RX/TX
    word-port selectors. Capture source is widened to seven bits so locals in
    cells 16 and 17 remain usable; cmp_dynamic moves to bit 126.
    """
    kinds = ['logic', 'timer', 'timer', 'timer', 'timer', 'io',
             'timer', 'crc', 'shifter', 'timer', 'shifter', 'io',
             'io', 'shifter', 'shifter', 'logic', 'timer', 'logic']
    windows = [[r * 6 + c, r * 6 + c + 1,
                (r + 1) * 6 + c, (r + 1) * 6 + c + 1]
               for r in range(2) for c in range(5)]
    c = make_contract(3, 6, kinds, [1] * 18, 7,
                      'mesh_3x6_sh4tc7_io3_abi_win_T2', actor=True,
                      merged_tc=True,
                      group={'w': 2, 'h': 2, 'T': 2, 'split': 1,
                             'overlap': True, 'cells': windows})
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = {'held_status': True}
    c['layout'] = dict(c['layout'],
                       actor=dict(c['layout']['actor'], registered=True),
                       capture_source_bits=7, cmp_dynamic_bit=126,
                       cmp_capture_match_bit=125)
    return c
