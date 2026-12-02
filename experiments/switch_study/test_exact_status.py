#!/usr/bin/env python3
"""SAT, UNSAT, timeouts and solver failures are distinct outcomes."""
from types import SimpleNamespace
from unittest.mock import patch
import subprocess

from exact import exact

source = ('opin', 0, 0)
sink = ('ipin', 0, 0)
rrg = SimpleNamespace(out={source: [(sink, 1)]}, into={sink: [(source, 1)]})
nets = [{'name': 'n', 'source': source, 'sinks': [sink]}]


def run(result):
    with patch('exact.subprocess.run', return_value=result):
        return exact(rrg, nets, K=1)


def main():
    assert run(SimpleNamespace(stdout='sat\n', stderr='', returncode=0))[0] is True
    assert run(SimpleNamespace(stdout='unsat\n', stderr='', returncode=0))[0] is False
    assert run(SimpleNamespace(stdout='solver error: unsat option unknown\n', stderr='', returncode=1))[0] is None
    with patch('exact.subprocess.run', side_effect=FileNotFoundError('missing solver')):
        assert exact(rrg, nets, K=1)[0] is None
    with patch('exact.subprocess.run', side_effect=subprocess.TimeoutExpired('solver', 1)):
        assert exact(rrg, nets, K=1)[0] is None
    print('PASS bounded SAT solver result classification')


if __name__ == '__main__':
    main()
