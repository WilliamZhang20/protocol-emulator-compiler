#!/usr/bin/env python3
"""Sanity checks of the screening model's basic capacity and accounting."""
from service_model import MODES, run


def check_accounting(result):
    for stream in result['per_stream']:
        if stream['direction'] == 'rx':
            assert stream['generated'] == stream['transferred'] + stream['remaining_queued'] + stream['missed']
        else:
            assert stream['generated'] == stream['transferred'] + stream['missed']
        if stream['endpoint'] == 'memory' and stream['direction'] == 'tx':
            assert stream['remaining_queued'] + stream['outstanding'] <= 2


def main():
    for mode in MODES:
        for same in (False, True):
            for host in (80, 400):
                r = run([('tx', 128), ('rx', 128)], mode, host, same, (0, 0), byte_count=20)
                assert r['missed'] == 0
                check_accounting(r)
    base = run([('rx', 160), ('rx', 160)], MODES[0], 400, True, (0, 0), byte_count=20)
    dual = run([('rx', 160), ('rx', 160)], MODES[1], 400, False, (0, 0), byte_count=20)
    assert base['missed'] > 0 and dual['missed'] == 0
    check_accounting(base)
    check_accounting(dual)
    single = run([('rx', 480)] * 3, MODES[0], 400, True, (0, 0, 0), byte_count=1)
    assert single['missed'] == 0 and all(s['transferred'] == 1 for s in single['per_stream'])
    check_accounting(single)
    print('PASS service model accounting and endpoint stress checks')

if __name__ == '__main__':
    main()
