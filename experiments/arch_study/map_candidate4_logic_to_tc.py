#!/usr/bin/env python3
"""Map the fixed 1,030-program architecture-study corpus on the P12 kind map."""
import json
import os
import sys
import time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'backend'))
sys.path.insert(0, str(HERE))
from arrange import evaluate, demand_weights, rrg_of
from sweep import designs, combo_designs
from mapping.router import Netlist, Placement, MapError
from collections import Counter

KINDS = ['lg','tc','lg','sh','tc', 'tc','crc','sh','io','sh', 'sh','io','tc','tc','tc']
OUT = Path(os.environ.get('CANDIDATE4_MAPPING_OUT', HERE / 'candidate4_logic_to_tc_cell1_mapping.json'))
start = time.time()
ds = designs()
ds.update(combo_designs(1000, 13, '3', fit_resources=False))
weights = demand_weights(ds)
result = evaluate(KINDS, 'candidate4_logic_to_tc_cell1', ds, weights)
rrg = rrg_of(KINDS, 'candidate4_logic_to_tc_cell1')
shortage_counts = Counter()
shortage_details = []
for name in result['failed']:
    try:
        Placement(rrg, Netlist([ds[name]]))
    except MapError as error:
        why = str(error)
        if error.cls == 'resources' and 'not enough ' in why:
            shortages = [item.strip() for item in why.split('not enough ', 1)[1].split(',')]
            shortage_counts.update(shortages)
        else:
            shortages = []
        shortage_details.append({'program': name, 'class': error.cls, 'reason': why,
                                 'shortages': shortages})
    else:
        shortage_details.append({'program': name, 'class': 'unexpectedly placed',
                                 'reason': '', 'shortages': []})
out = {
    'corpus': {'programs': len(ds), 'single_programs': 30, 'generated_combinations': 1000, 'combo_seed': 13},
    'kind_map_rows': ['lg tc lg sh tc', 'tc crc sh io sh', 'sh io tc tc tc'],
    'resources': {'shifter':4,'timer_counter':6,'io':2,'logic':2,'crc':1},
    'mapping_method': 'GroupsRRG compiler placement/routing census via arrange.evaluate; first routed placement, up to 400 candidates per program',
    'demand_weights': weights,
    'result': result,
    'resource_shortage_frequency': dict(shortage_counts),
    'resource_failure_details': shortage_details,
    'elapsed_seconds': round(time.time()-start, 1),
    'limitations': ['Unweighted generated corpus, not product requirements', 'Compiler map differs from full-chip PNR model and does not prove pin behavior or signoff']
}
OUT.write_text(json.dumps(out, indent=2, default=lambda x: dict(x))+'\n')
print(json.dumps({'output':str(OUT),'programs':len(ds),'mapped':result['mapped'],'failures':result['failures'],'mean_grid':result['mean_grid'],'mean_window':result['mean_window'],'elapsed_seconds':out['elapsed_seconds']},indent=2), flush=True)
