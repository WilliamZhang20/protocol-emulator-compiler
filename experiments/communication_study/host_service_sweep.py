#!/usr/bin/env python3
"""Sweep ideal host service intervals for the RX/TX stress traffic.

This extends service_model.py's bounded case, but still treats one host byte
operation as a zero-extra-latency service event. The phase set is deliberately
small and declared in the output; it is not exhaustive or a chip measurement.
"""
import json
from pathlib import Path

from service_model import MODES, run

WORKLOADS = {
    'two_rx_one_tx': [('rx', 160), ('rx', 160), ('tx', 160)],
    'two_tx_one_rx': [('tx', 160), ('tx', 160), ('rx', 160)],
}
HOST_PERIODS = [16, 24, 32, 40, 48, 56, 64, 72, 80, 96, 112, 128, 160,
                192, 256, 320, 400]
PHASES = [(0, 0, 0), (0, 1, 2), (0, 40, 80), (80, 0, 80),
          (159, 0, 80), (80, 159, 0)]
TOPOLOGIES = [
    ('one_shared_pair_spread', MODES[0], False),
    ('one_shared_pair_same_bank', MODES[0], True),
    ('two_pairs_per_bank', MODES[1], False),
    ('two_shared_pairs_spread', MODES[2], False),
    ('two_shared_pairs_same_bank', MODES[2], True),
]


def main():
    results = []
    for workload_name, workload in WORKLOADS.items():
        for topology, mode, same_bank in TOPOLOGIES:
            for host_period in HOST_PERIODS:
                trials = [run(workload, mode, host_period, same_bank, phase,
                              byte_count=160) for phase in PHASES]
                worst = max(trials, key=lambda r: (r['missed'],
                                                   max(s['max_bank_wait'] for s in r['per_stream'])))
                results.append({
                    'workload': workload_name,
                    'topology': topology,
                    'host_period_clocks_per_operation': host_period,
                    'bytes_per_stream': 160,
                    'sampled_phases': [list(x) for x in PHASES],
                    'missed_worst_sample': worst['missed'],
                    'peak_bank_wait_worst_sample': max(
                        s['max_bank_wait'] for s in worst['per_stream']),
                    'trials_with_misses': sum(r['missed'] > 0 for r in trials),
                    'worst_result': worst,
                })
    out = Path(__file__).with_name('host_sweep_results.json')
    out.write_text(json.dumps(results, indent=2, sort_keys=True) + '\n')
    print(f'wrote {len(results)} rows to {out}')


if __name__ == '__main__':
    main()
