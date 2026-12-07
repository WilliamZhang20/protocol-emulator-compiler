#!/usr/bin/env python3
"""Extract comparable signoff and routing metrics from an archived LibreLane run."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

p = argparse.ArgumentParser()
p.add_argument('run', type=Path, help='LibreLane run directory (containing final/)')
p.add_argument('--out', type=Path, required=True)
a = p.parse_args()
m = json.loads((a.run / 'final/metrics.json').read_text())
sta = (a.run / '63-openroad-stapostpnr/nom_slow_1p08V_125C/sta.log').read_text()
fanout = sta.rsplit('max fanout\n\nPin', 1)[1].split('report_parasitic_annotation', 1)[0]
violations = [line.strip() for line in fanout.splitlines() if '(VIOLATED)' in line]
groups = Counter('clock_leaf' if line.startswith('clkbuf_leaf_') else 'other' for line in violations)
slew = sta.rsplit('max slew\n\nPin', 1)[1].split('max fanout', 1)[0]
slew_rows = [line.strip() for line in slew.splitlines() if '(VIOLATED)' in line]
antenna = (a.run / '54-openroad-checkantennas-1/reports/antenna_summary.rpt').read_text()
grt = (a.run / '46-openroad-globalrouting/openroad-globalrouting.log').read_text()
congestion = grt.rsplit('Final congestion report:', 1)[1].split('Total wirelength:', 1)[0]
keys = ['design__instance__area__stdcell', 'design__instance__area__macros',
        'design__instance__utilization', 'timing__setup__ws__corner:nom_slow_1p08V_125C',
        'timing__hold__ws__corner:nom_fast_1p32V_m40C', 'route__wirelength',
        'route__drc_errors', 'klayout__drc_error__count', 'design__lvs_error__count',
        'route__antenna_violation__count']
result = {'metrics': {k: m.get(k) for k in keys}, 'max_slew_rows': slew_rows,
          'fanout_counts': dict(groups), 'nonclock_fanout_rows':
          [line for line in violations if not line.startswith('clkbuf_leaf_')],
          'antenna_summary': antenna, 'global_route_congestion': congestion}
a.out.write_text(json.dumps(result, indent=2) + '\n')
print(f"wrote {a.out}: {len(slew_rows)} slew pins, {len(violations)} fanout pins")
