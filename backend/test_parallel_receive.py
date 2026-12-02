#!/usr/bin/env python3
"""Source-level parallel receive and its bounded window implementation."""
import copy
import json
import os
import subprocess
from pathlib import Path

from build import FRONTEND, build, contract_named
from lowering.frontend import LowerError, model_ir
from lowering.parallel import decode_capture, expand

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'experiments/heldout/sd_parallel_receive.spt'


def main():
    target = contract_named('mesh_3x5_A3H_win')
    ir = model_ir(FRONTEND, SOURCE)
    op = next(x for x in ir['items'] if x['kind'] == 'parallel_receive')
    assert op['name'] == 'capture' and len(op['data']) == 4
    assert not any(x['kind'] == 'resource' for x in ir['items'])
    _, plan, interface, result = build(target, SOURCE)
    assert len(plan['tests']) == 3 and len(interface['parallel_receivers']) == 1
    assert len(result['binding']) > 0
    assert decode_capture([0xA5], [0x5A], [0x38, 0x47, 0x80]) == bytes([0xA5, 0x5A, 0xC3, 0x96])
    for a, b, c in [([], [0], [0, 0, 0]), ([0], [0], [0x80, 0, 0])]:
        try: decode_capture(a, b, c)
        except ValueError: pass
        else: raise AssertionError('bad capture accepted')
    for mutation in ('period', 'edge', 'duplicate', 'unknown', 'framing', 'padding', 'setup', 'hold'):
        bad = copy.deepcopy(ir)
        item = next(x for x in bad['items'] if x['kind'] == 'parallel_receive')
        if mutation == 'period': item['min_period_cycles'] = '59'
        elif mutation == 'edge': item['clock']['field'] = 'fall'
        elif mutation == 'duplicate': item['data'][1] = item['data'][0]
        elif mutation == 'unknown': item['data'][1]['name'] = 'unknown'
        elif mutation == 'framing': item['symbols'] = 9
        elif mutation == 'padding': item['padding'] = 1
        elif mutation == 'setup': item['setup_cycles'] = '29'
        else: item['hold_cycles'] = '29'
        try: expand(bad, FRONTEND)
        except LowerError as e: assert e.cls == 'compiler', str(e)
        else: raise AssertionError(f'{mutation} incorrectly accepted')
    # A capacity failure of this one implementation is not proof that the
    # high-level operation cannot be implemented by another schedule.
    smaller = copy.deepcopy(target)
    next(cell for cell in smaller['cells'] if cell['kind'] == 'shifter')['kind'] = 'none'
    try: build(smaller, SOURCE)
    except LowerError as e:
        assert e.cls == 'compiler' and 'alternative schedules not searched' in str(e), str(e)
    else: raise AssertionError('undersized schedule unexpectedly mapped')
    print('PASS source-level parallel receive, adapter, and bounded rejections')


if __name__ == '__main__': main()
