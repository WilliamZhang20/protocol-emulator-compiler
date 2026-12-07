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


def without_spans(value):
    if isinstance(value, dict):
        return {key: without_spans(child) for key, child in value.items() if key != 'source_span'}
    if isinstance(value, list):
        return [without_spans(child) for child in value]
    return value


def main():
    target = contract_named('mesh_3x5_A3H_win')
    ir = model_ir(FRONTEND, SOURCE)
    op = next(x for x in ir['items'] if x['kind'] == 'parallel_receive')
    assert op['name'] == 'capture' and len(op['data']) == 4
    typed = next(x for x in ir['fabric_ops'] if x['kind'] == 'window_capture')
    assert typed['streams'] == ['_parallel_capture_d0', '_parallel_capture_d1', '_parallel_capture_d23']
    assert typed['resources'] == {
        'lane0_shifter': '_parallel_capture_lane0',
        'lane1_shifter': '_parallel_capture_lane1',
        'paired_shifter': '_parallel_capture_paired',
        'timer': '_parallel_capture_twice',
        'counter': '_parallel_capture_samples',
    }
    assert not any(x['kind'] == 'resource' for x in ir['items'])
    assert sum(x['kind'] == 'resource' for x in ir['fabric_items']) == 5
    assert sum(x['kind'] == 'register' for x in ir['fabric_items']) == 2
    assert sum(x['kind'] == 'stream' and x['name'].startswith('_parallel_capture_')
               for x in ir['fabric_items']) == 3
    expanded, _ = expand(ir, FRONTEND)
    reference, _ = expand(ir, FRONTEND, use_fabric=False)
    generated = lambda design: [without_spans(x) for x in design['items']
                                if x.get('name', '').startswith('_parallel_capture_') or x['kind'] == 'flags']
    assert generated(expanded) == generated(reference)
    generated_inputs = lambda design: sorted(
        json.dumps(without_spans(x), sort_keys=True) for x in design['connections']['inputs']
        if x.get('consumer', '').startswith('_parallel_capture_'))
    assert generated_inputs(expanded) == generated_inputs(reference)
    collision = copy.deepcopy(ir)
    collision['items'].append({'kind': 'resource', 'name': typed['resources']['timer']})
    try: expand(collision, FRONTEND)
    except LowerError as error: assert 'collide' in str(error), str(error)
    else: raise AssertionError('CIRCT expansion silently accepted a generated-name collision')
    bits, plan, interface, result = build(target, SOURCE)
    # CIRCT's typed window_capture lowering and the retained Python source
    # reference must produce the same schedule and exact hardware image.
    ref_bits, ref_plan, ref_interface, ref_result = build(target, SOURCE, use_circt_fabric=False)
    assert bits == ref_bits
    assert result['bits'] == ref_result['bits']
    assert plan == ref_plan
    assert interface == ref_interface
    assert result['binding'] == ref_result['binding']
    assert result['netlist'].blocks == ref_result['netlist'].blocks
    assert result['netlist'].consumers == ref_result['netlist'].consumers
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
