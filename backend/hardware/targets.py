"""Window-switch ASIC and I3C resource-screen target."""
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
    """Production baseline plus the matched 4-logic I3C resource screen."""
    current = window_asic()
    kinds = ['logic', 'logic', 'logic', 'logic', 'timer',
             'timer', 'crc', 'shifter', 'io', 'shifter',
             'shifter', 'io', 'timer', 'shifter', 'timer']
    windows = [[0, 1, 5, 6], [1, 2, 6, 7], [2, 3, 7, 8], [3, 4, 8, 9],
               [5, 6, 10, 11], [6, 7, 11, 12], [7, 8, 12, 13], [8, 9, 13, 14]]
    c = make_contract(3, 5, kinds, [1] * 15, 6,
                      'mesh_3x5_sh4tc4lg4_win', actor=True, merged_tc=True,
                      group={'w': 2, 'h': 2, 'T': 2, 'split': 1,
                             'overlap': True, 'cells': windows})
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = {'held_status': True}
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return [current, c]
