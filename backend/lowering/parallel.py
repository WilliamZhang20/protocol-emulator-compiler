"""Lower source-level parallel capture to a measured window-fabric schedule.

This first schedule is deliberately bounded to one receiver, four inputs,
rising-edge sampling and a 60-cycle minimum period. Its output consists of
three physical byte streams with explicit adapter metadata. It does not claim
continuous block framing or CRC support.
"""
import copy
import tempfile
from pathlib import Path

from lowering.frontend import LowerError, model_ir


def expand(ir, frontend):
    operations = [i for i in ir['items'] if i['kind'] == 'parallel_receive']
    if not operations:
        return ir, []
    if len(operations) != 1:
        raise LowerError('compiler', 'parallel_receive: only one receiver is lowered so far')
    op = operations[0]
    name, clock, data = op['name'], op['clock'], op['data']
    if (op['arm_edges'], op['symbols'], op['drain_edges'], op['padding']) != (1, 8, 3, 0):
        raise LowerError('compiler', f'{name}: only framing (1 arming edge, 8 symbols, 3 drain edges, zero padding) is lowered so far')
    if len(data) != 4 or clock.get('field') != 'rise':
        raise LowerError('compiler', f'{name}: only four inputs sampled on a rising edge are lowered so far')
    if int(op['min_period_cycles']) < 60:
        raise LowerError('compiler', f'{name}: schedule has only been validated at periods of at least 60 cycles')
    if int(op['setup_cycles']) < 30 or int(op['hold_cycles']) < 30:
        raise LowerError('compiler', f'{name}: schedule is only validated for at least 30 cycles setup and hold')
    clk = clock['object']['name']
    pins = [x['name'] for x in data]
    declarations = {i['name']: i for i in ir['items'] if i['kind'] == 'pin'}
    if len(set([clk, *pins])) != 5:
        raise LowerError('compiler', f'{name}: clock and input pins must be distinct')
    for pin in [clk, *pins]:
        if pin not in declarations or declarations[pin]['mode'] != 'in':
            raise LowerError('compiler', f'{name}: {pin} must be a declared input pin')
    prefix = f'_parallel_{name}_'
    generated = [prefix + x for x in ('idle', 'lane0', 'lane1', 'twice', 'samples', 'select', 'muxed', 'paired', 'd0', 'd1', 'd23')]
    existing = {i.get('name') for i in ir['items']}
    for item in ir['items']:
        if item['kind'] == 'events':
            existing.update(item['names'])
        elif item['kind'] == 'flags':
            existing.update(flag[0] for flag in item['flags'])
    if existing.intersection(generated):
        raise LowerError('compiler', f'{name}: generated name collides with a declaration')
    idle, a, b, twice, count, select, mux, paired, d0, d1, d23 = generated
    source = f'''clock {ir["clock_hz"]} Hz
''' + ''.join(f'pin {pin}: in\n' for pin in [clk, *pins]) + f'''
flag {idle} = 0
shifter {a} {{ frame: [data(8, msb_first)], start: {clk}.rise, shift: {clk}.rise, sample: {pins[0]} at {clk}.rise }}
shifter {b} {{ frame: [data(8, msb_first)], start: {clk}.rise, shift: {clk}.rise, sample: {pins[1]} at {clk}.rise }}
timer {twice} {{ every: 8 cycles, pulse, run: {clk}.rise until {count}.reached }}
counter {count} {{ count: {twice}.tick, limit: 2, clear: {clk}.rise }}
reg {select} on {twice}.tick = !{select}
reg {mux} = if {select} {{ {pins[3]} }} else {{ {pins[2]} }}
shifter {paired} {{ frame: [data(8, msb_first)], start: {clk}.rise, shift: {twice}.tick, sample: {mux} at {twice}.tick, burst, end: {idle} }}
export stream {d0}: {a} -> host
export stream {d1}: {b} -> host
export stream {d23}: {paired} -> host
'''
    with tempfile.TemporaryDirectory(prefix='spatial-parallel-') as tmp:
        source_path = Path(tmp) / 'implementation.spt'
        source_path.write_text(source)
        impl = model_ir(frontend, source_path)
    result = copy.deepcopy(ir)
    result['items'] = [i for i in result['items'] if i['kind'] != 'parallel_receive']
    result['items'].extend(i for i in impl['items'] if i['kind'] not in ('clock', 'pin'))
    result['connections']['inputs'].extend(impl['connections']['inputs'])
    return result, [{'name': name, 'width': 4, 'min_period_cycles': int(op['min_period_cycles']), 'setup_cycles': int(op['setup_cycles']), 'hold_cycles': int(op['hold_cycles']),
                     'streams': [d0, d1, d23], 'pair_prefix_bits': 2, 'padding': 0,
                     'symbol_order': pins, 'status': 'bounded_probe',
                     'framing': 'one arming edge, eight payload edges, three drain edges'}]


def decode_capture(lane0, lane1, paired):
    """Decode the explicitly framed eight-symbol probe into four lane bytes."""
    if len(lane0) != 1 or len(lane1) != 1 or len(paired) != 3:
        raise ValueError('one capture requires 1, 1 and 3 physical bytes')
    bits = [(byte >> shift) & 1 for byte in paired for shift in range(7, -1, -1)]
    if any(bits[:2]) or any(bits[18:]):
        raise ValueError('capture violates the declared zero-padding requirement')
    payload = bits[2:18]
    lane2 = sum(bit << (7 - i) for i, bit in enumerate(payload[0::2]))
    lane3 = sum(bit << (7 - i) for i, bit in enumerate(payload[1::2]))
    return bytes([lane0[0], lane1[0], lane2, lane3])


def lower_test_plan(plan, receivers):
    """Lower bounded logical capture assertions to physical stream assertions.

    The simulator executes the resulting ordinary reads. The production host
    interface still carries explicit adapter metadata for decoding real data.
    """
    result = copy.deepcopy(plan)
    by_name = {r['name']: r for r in receivers}
    for test in result['tests']:
        steps = []
        seen = set()
        for step in test['steps']:
            name = step.get('target', {}).get('stream')
            if name not in by_name:
                steps.append(step)
                continue
            if step['op'] != 'read' or step['count'] != 4 or len(step.get('expect', [])) != 4:
                raise LowerError('compiler', f'{name}: bounded capture supports one read of four lane bytes')
            if name in seen:
                raise LowerError('compiler', f'{name}: repeated captures are not lowered yet')
            seen.add(name)
            a, b, c, d = step['expect']
            bits = [0, 0] + [bit for k in range(7, -1, -1) for bit in ((c >> k) & 1, (d >> k) & 1)] + [0] * 6
            paired = [sum(bits[offset + k] << (7-k) for k in range(8)) for offset in (0, 8, 16)]
            for stream, data in zip(by_name[name]['streams'], ([a], [b], paired)):
                steps.append({'op': 'read', 'target': {'stream': stream}, 'count': len(data),
                              'expect': data, 'line': step['line']})
        test['steps'] = steps
    return result
