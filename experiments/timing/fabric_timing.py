#!/usr/bin/env python3
"""Check a conditional pin-to-pin timeline against an A3H mapped design.

This intentionally supports one path shape: an input edge drives a control
actor transition, whose registered, constant state output drives a pad.
Unsupported shapes fail closed. This is a cycle model, not physical STA.
"""
import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from build import build
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
def contract_named(name):
    return next(c for c in logic_meshes() if c["name"] == name)


class TimingError(ValueError):
    pass


@dataclass(frozen=True)
class Stage:
    kind: str
    clocks: int
    detail: str


def analyze(contract, result, spec):
    """Validate a timeline against placed blocks, transition table and routes."""
    if contract.get('name') != 'mesh_3x5_A3H' or not contract['layout'].get('actor', {}).get('registered'):
        raise TimingError('cycle model is only validated for mesh_3x5_A3H')
    nl, binding = result['netlist'], result['binding']
    blocks, cs = nl.blocks, nl.consumers
    def one(values, what):
        if len(values) != 1:
            raise TimingError(f'{what}: expected one, found {len(values)}')
        return values[0]
    def consumer(block, sink):
        return one([(i, c) for i, c in enumerate(cs)
                    if c['block'] == block and c['sink'] == sink], f'{block}.{sink}')
    def route(sig, i):
        edges = result['routed']['trees'].get(sig, [])
        target = result['prob'].ipin_of[i]
        source = ('opin', binding[nl.signals[sig]['block']],
                  (result['prob'].slot[nl.signals[sig]['block']]
                   if nl.signals[sig]['local'] is None else nl.signals[sig]['local']))
        seen, todo = {source}, [source]
        while todo:
            node = todo.pop()
            for a, b in edges:
                if a == node and b not in seen:
                    seen.add(b); todo.append(b)
        if target not in seen:
            raise TimingError(f'no routed path from {source} to {target} for {sig}')
        return {'signal': sig, 'source': source, 'sink': target,
                'track_segments_in_net_tree': sum(1 for a, b in edges if b[0] == 'track')}
    name = spec['design']
    actor = one([k for k, v in blocks.items() if v.get('design') == name
                 and v.get('mode') == 'control' and v.get('machine') == spec['machine']], 'machine')
    machine = blocks[actor]
    try:
        before = machine['states'].index(spec['from_state'])
        after = machine['states'].index(spec['to_state'])
    except ValueError as e:
        raise TimingError(f'unknown state: {e}') from e
    matches = [(j, ev) for j, (ev, dest) in enumerate(machine['rows'][before])
               if ev and dest == after]
    pos, ev = one(matches, 'transition')
    # A competing higher-priority event invalidates a response bound.
    priority = any(e for e, _ in machine['rows'][before][:pos])
    in_i, in_c = consumer(actor, f's{ev - 1}')
    signal = in_c['sig']; event = blocks.get(signal, {})
    if event.get('kind') != 'io_out' or event.get('edge') != {'rise': 1, 'fall': 2}.get(spec['edge']):
        raise TimingError('transition input is not the requested pin edge')
    if event.get('qual') is not None or event.get('pin') != spec['input_pad']:
        raise TimingError('transition edge pin or qualification does not match')
    drv = one([k for k, v in blocks.items() if v.get('design') == name
               and v['kind'] == 'io_drv' and v['pin'] == spec['output_pad']], 'output pad driver')
    d_i, d = consumer(drv, 'value')
    prefix = actor + '.q'
    if not d['sig'].startswith(prefix) or not d['sig'][len(prefix):].isdigit():
        raise TimingError('pad value is not directly driven by this actor')
    q = int(d['sig'][len(prefix):])
    if blocks[drv]['push_pull'] or blocks[drv]['invert']:
        raise TimingError('only non-inverted open-drain output supported')
    if consumer(drv, 'enable')[1]['sig'] != '#1':
        raise TimingError('pad driver enable is not constant')
    if machine['outs'][before][q] != 1 or machine['outs'][after][q] != 0:
        raise TimingError('state output must change from release to drive low')
    routes = [route(signal, in_i), route(d['sig'], d_i)]
    stages = [Stage('synchronized_pin_edge', 3, 'two synchronizer flops and registered edge output'),
              Stage('state_transition', 1, 'control actor samples its event'),
              Stage('registered_state_output', 1, 'actor registers the low output; pad drive is combinational')]
    elapsed = sum(s.clocks for s in stages)
    deadline = spec['deadline_clocks']
    if not isinstance(deadline, int) or isinstance(deadline, bool) or deadline < 1:
        raise TimingError('deadline_clocks must be a positive integer')
    return {'schema': 'fabric.timing.v1', 'spec': spec, 'actor_cell': binding[actor],
            'routes': routes, 'stages': [asdict(s) for s in stages],
            'response_sampling_edges': elapsed, 'deadline_clocks': deadline,
            'meets_deadline': elapsed <= deadline,
            'assumptions': ['Input edge is stable before the first sampling clock; asynchronous phase is not modeled.',
              f'The machine is in {spec["from_state"]} when the event arrives; run and configuration stay stable.',
              ('Higher-priority transitions do not fire simultaneously.' if priority else 'The triggering transition has no higher-priority competitor.'),
              'Mapped combinational routes meet the implementation clock period; pad and electrical delays are excluded.'],
            'limitations': ['Checks this conditional response only, not reachability, complete I2C timing, or physical STA.',
                            'The 3+1+1 cycle model is specific to registered-actor A3H RTL.']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('contract'); p.add_argument('source', type=Path); p.add_argument('spec', type=Path)
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    try:
        contract = contract_named(a.contract)
        _, _, _, result = build(contract, a.source)
        report = analyze(contract, result, json.loads(a.spec.read_text()))
    except (TimingError, KeyError, ValueError) as e:
        p.exit(2, f'timing: {e}\n')
    data = json.dumps(report, indent=2) + '\n'
    if a.output: a.output.write_text(data)
    print(data, end='')
    return 0 if report['meets_deadline'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
