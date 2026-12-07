#!/usr/bin/env python3
"""Cycle-level architecture screening model, not RTL or a full protocol simulator.

Each stream produces/consumes one byte at a fixed period. Memory grants one
request/bank/cycle, round robin; a read returns two cycles after grant. Each
reader has two total FIFO + outstanding credits, each writer a two-byte FIFO.
The baseline's extra RX/TX channels have one-byte host holding registers.
The host completes at most one such transfer each host_period clocks, with
zero extra latency; otherwise it requests one memory access at those ticks.
This deliberately favors the host path. No protocol backpressure is assumed.
"""
import argparse
from collections import deque
from itertools import product
import json
from pathlib import Path

WORKLOADS = {
    'spi_full_duplex': ([('tx', 128), ('rx', 128)], 80),
    'usb_full_duplex_stress': ([('tx', 264), ('rx', 264)], 80),
    'ethernet_tx_rx_stress': ([('tx', 32), ('rx', 32)], 80),
    'two_rx_one_tx': ([('rx', 160), ('rx', 160), ('tx', 160)], 80),
    'two_tx_one_rx': ([('tx', 160), ('tx', 160), ('rx', 160)], 80),
    # Four concurrent streams model two full-duplex shifters; pin and PE
    # feasibility for a specific protocol is not asserted by this model.
    'two_full_duplex_hypothetical': ([('tx', 128), ('rx', 128), ('tx', 128), ('rx', 128)], 80),
    # Three result streams, each one byte: the actual bounded SD workload.
    'sd_bounded_one_shot': ([('rx', 480), ('rx', 480), ('rx', 480)], 1),
    # An extrapolation at the same nominal rate; not supported by that SD program.
    'three_rx_sd_rate_continuous_hypothetical': ([('rx', 480), ('rx', 480), ('rx', 480)], 80),
}
MODES = ('one_shared_pair', 'two_pairs_per_bank', 'two_shared_pairs')


def run(workload, mode, host_period, same_bank, phases, byte_count=80):
    # Locally pinned pairs cannot cross banks. The shared pair model permits
    # each stream to be placed in either bank (no cross-bank transfers here).
    slots = {'tx': 0, 'rx': 0}
    streams = []
    for direction, period in workload:
        slot = slots[direction]
        slots[direction] += 1
        limit = 1 if mode == 'one_shared_pair' else 2
        memory = slot < limit
        if mode == 'two_pairs_per_bank':
            bank = slot if memory else None
        elif same_bank:
            bank = 0 if memory else None
        else:
            # First read and first write separate; additional endpoints are
            # spread to their opposite bank. This is a static placement, not
            # a run-time choice or a search over legal memory allocations.
            bank = ((direction == 'rx') ^ (slot % 2 == 1)) if memory else None
            bank = int(bank) if bank is not None else None
        streams.append(dict(direction=direction, period=period, slot=slot,
                            memory=memory, bank=bank, queued=2 if direction == 'tx' and memory else int(direction == 'tx'),
                            returns=[], issues=0, drops=0, generated=0, transferred=0, host=0))
    clients = [[('host', -1)] + [('s', i) for i, s in enumerate(streams) if s['memory'] and s['bank'] == b]
               for b in range(2)]
    rr = [0, 0]
    host_rr = 0
    denials = [0, 0]
    max_wait = [0] * len(streams)
    wait = [0] * len(streams)
    # Stop on completion, allowing return/drain after the last arrival.
    final = (max(p * (byte_count - 1) + phase for (_, p), phase in zip(workload, phases))
             + host_period * (len(streams) + 1) + 80)
    for t in range(final + 1):
        for s in streams:
            due = sum(x == t for x in s['returns'])
            if due:
                s['returns'] = [x for x in s['returns'] if x != t]
                s['queued'] += due
        # Byte deadlines and source arrivals. TX queues begin filled to model
        # bounded prefetch; no missed deadline is repaired in this model.
        for i, s in enumerate(streams):
            if t >= phases[i] and (t - phases[i]) % s['period'] == 0 and s['generated'] < byte_count:
                s['generated'] += 1
                if s['direction'] == 'rx':
                    capacity = 2 if s['memory'] else 1
                    if s['queued'] == capacity:
                        s['drops'] += 1
                    else:
                        s['queued'] += 1
                elif s['queued']:
                    s['queued'] -= 1
                    s['transferred'] += 1
                else:
                    s['drops'] += 1
        # A host operation is conservatively bounded by a fixed service slot;
        # scheduling is round-robin across eligible host holding registers.
        host_tick = t % host_period == 0
        host_uses_bank = host_tick
        if host_tick:
            eligible = [i for i, s in enumerate(streams) if not s['memory'] and
                        ((s['direction'] == 'rx' and s['queued']) or
                         (s['direction'] == 'tx' and not s['queued']))]
            if eligible:
                i = next((j for j in sorted(eligible) if j >= host_rr), min(eligible))
                s = streams[i]
                if s['direction'] == 'rx':
                    s['queued'] -= 1
                    s['transferred'] += 1
                else:
                    s['queued'] += 1
                s['host'] += 1
                host_rr = (i + 1) % len(streams)
                host_uses_bank = False
        for b in range(2):
            group = clients[b]
            requests = []
            for kind, i in group:
                if kind == 'host':
                    requests.append(host_uses_bank and b == 0)
                else:
                    s = streams[i]
                    requests.append((s['direction'] == 'rx' and s['queued'] > 0) or
                                    (s['direction'] == 'tx' and s['generated'] < byte_count and
                                     s['queued'] + len(s['returns']) < 2))
            selected = next((j for d in range(len(group))
                             for j in [(rr[b] + d) % len(group)] if requests[j]), None)
            for j, (kind, i) in enumerate(group):
                if kind == 's' and requests[j]:
                    if j == selected:
                        max_wait[i] = max(max_wait[i], wait[i]); wait[i] = 0
                    else:
                        wait[i] += 1; denials[b] += 1
            if selected is not None:
                rr[b] = (selected + 1) % len(group)
                kind, i = group[selected]
                if kind == 's':
                    s = streams[i]
                    s['issues'] += 1
                    if s['direction'] == 'rx':
                        s['queued'] -= 1; s['transferred'] += 1
                    else:
                        s['returns'].append(t + 2)
    return dict(missed=sum(s['drops'] for s in streams),
                per_stream=[dict(direction=s['direction'], period=s['period'], bank=s['bank'],
                                 endpoint=('memory' if s['memory'] else 'host_register'),
                                 missed=s['drops'], generated=s['generated'],
                                 transferred=s['transferred'], host_transfers=s['host'],
                                 remaining_queued=s['queued'], outstanding=len(s['returns']),
                                 max_bank_wait=max_wait[i]) for i, s in enumerate(streams)],
                bank_denials=denials)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    results = []
    for name, (workload, byte_count) in WORKLOADS.items():
        # Deliberately sample coincident, one-cycle staggered, and half-byte
        # phases; this is not an exhaustive proof over all phases.
        offsets = [[0, p // 2] if len(workload) > 3 else [0, 1, p // 2] for _, p in workload]
        for host in (80, 400):
            for same_bank in (False, True):
                for mode in MODES:
                    if mode == 'two_pairs_per_bank' and same_bank:
                        continue  # per-bank endpoints cannot all use one bank
                    trials = [(phase, run(workload, mode, host, same_bank, phase, byte_count))
                              for phase in product(*offsets)]
                    phase, worst = max(trials, key=lambda v: (v[1]['missed'],
                                       max(s['max_bank_wait'] for s in v[1]['per_stream'])))
                    results.append(dict(workload=name, mode=mode, host_period=host,
                                        placement=('bank_pinned' if mode == 'two_pairs_per_bank' else
                                                   'same_bank' if same_bank else 'spread'),
                                        bytes_per_stream=byte_count,
                                        sampled_phases=len(trials), failed_phases=sum(r['missed'] > 0 for _, r in trials),
                                        peak_bank_wait=max(s['max_bank_wait'] for _, r in trials for s in r['per_stream']),
                                        worst_phase=phase, **worst))
    args.output.write_text(json.dumps(results, indent=2, sort_keys=True) + '\n')
    print('modeled', len(results), 'cases')

if __name__ == '__main__':
    main()
