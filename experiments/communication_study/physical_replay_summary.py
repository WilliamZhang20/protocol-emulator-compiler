#!/usr/bin/env python3
"""Summarize completed Liberty/route replay; missing stages are reported, not passed."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('run', type=Path, help='LibreLane replay run directory')
args = parser.parse_args()
matches = list(args.run.glob('*-openroad-stapostpnr/state_out.json'))
if len(matches) != 1:
    raise SystemExit('post-route STA is not complete')
state = json.loads(matches[0].read_text())
m = state['metrics']
fields = ['design__instance__area__stdcell', 'design__instance__utilization',
          'timing__setup__ws__corner:nom_slow_1p08V_125C',
          'timing__hold__ws__corner:nom_fast_1p32V_m40C',
          'design__max_slew_violation__count', 'design__max_fanout_violation__count',
          'route__antenna_violation__count', 'route__drc_errors', 'route__wirelength']
print(json.dumps({k: m.get(k) for k in fields}, indent=2))
print('Replay ends at post-route STA; it does not establish GDS, KLayout DRC, LVS or precheck.')
