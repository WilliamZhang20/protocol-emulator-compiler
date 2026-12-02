#!/usr/bin/env python3
"""Compare CIRCT Mealy analysis against an independent source-model oracle."""
import os
from pathlib import Path
import random
import subprocess
import tempfile

from lowering.circt_bridge import load_source_ir

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = os.environ.get('SPATIAL_FRONTEND', str(ROOT / 'target/debug/spatial'))
LIBRARY = os.environ['SPATIAL_CIRCT_LIB']

def oracle(nstates, inputs, transitions):
    reachable = {0}
    todo = [0]
    while todo:
        state = todo.pop()
        for mask in range(1 << inputs):
            nxt, _ = transitions.get((state, mask), (state, 0))
            if nxt not in reachable:
                reachable.add(nxt)
                todo.append(nxt)
    groups = [set(reachable)]
    while True:
        index = {s: i for i, group in enumerate(groups) for s in group}
        refined = []
        for group in groups:
            buckets = {}
            for state in sorted(group):
                signature = tuple((action, index[nxt]) for mask in range(1 << inputs)
                                  for nxt, action in [transitions.get((state, mask), (state, 0))])
                buckets.setdefault(signature, set()).add(state)
            refined.extend(buckets.values())
        if len(refined) == len(groups):
            groups = refined
            break
        groups = refined
    return {'reachable_states': sorted(reachable),
            'unreachable_state_count': nstates - len(reachable),
            'equivalence_classes': sorted([sorted(g) for g in groups])}


def main():
    rng = random.Random(0x51A71A1)
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'machine.spt'
        for case in range(120):
            nstates = rng.randint(1, 15)
            inputs = rng.randint(1, 2)
            names = 'x' if inputs == 1 else 'x, y'
            rows = []
            transitions = {}
            for state in range(nstates):
                for mask in range(1 << inputs):
                    if rng.randrange(4) == 0:
                        continue
                    levels = ' '.join('high' if (mask >> i) & 1 else 'low' for i in range(inputs))
                    destination = rng.randrange(nstates)
                    action_id = 0 if rng.randrange(3) == 0 else rng.randint(1, 4)
                    action = '' if not action_id else f' action {action_id}'
                    transitions[state, mask] = destination, action_id
                    rows.append(f'transition {state} {levels} -> {destination}{action}')
            source.write_text(f'protocol p on {names} {{ ' + ' '.join(rows) + ' }')
            # The source language defines its state count as the highest state
            # referenced by a transition plus one, including holes.
            source_states = max([0] + [max(s, dst) for (s, _), (dst, _) in transitions.items()]) + 1
            expected = oracle(source_states, inputs, transitions)
            mlir = subprocess.check_output([FRONTEND, 'frontend-mlir', str(source)], text=True)
            actual = load_source_ir(LIBRARY, mlir)['protocols'][0]['analysis']
            actual['equivalence_classes'] = sorted(actual['equivalence_classes'])
            assert actual == expected, f'case {case}: {actual} != {expected}'
    print('PASS 120 randomized CIRCT protocol reachability and equivalence checks')


if __name__ == '__main__': main()
