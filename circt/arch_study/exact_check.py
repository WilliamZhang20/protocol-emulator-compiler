"""Exact (SAT) check of a variant on programs the heuristic did not route:
the first N annealed placements, K routing steps each (bounded, not a proof
over every placement).  python3 arch_study/exact_check.py VARIANT N K TAG NAME..."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / 'switch_study')]
from fabric_build import plan, model_ir, FRONTEND
from fabric_lower import lower
from fabric_map import Netlist, Placement, Problem, candidates
from variants import A3H, variants
from exact import exact

variant, N, K, tag = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
rrg = variants()[variant]
for name in sys.argv[5:]:
    src = HERE / f'combos{tag}' / f'{name}.spt'
    p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
    d = lower(ir, src.stem, p['pins'], A3H, static_control=True)
    nl = Netlist([d]); pl = Placement(rrg, nl); res = []
    for i, (binding, wl, how) in enumerate(candidates(pl, 20, 4000, 3000)):
        if i >= N:
            break
        ok, msg = exact(rrg, Problem(rrg, nl, pl, binding).nets, K=K)
        res.append(ok)
        if ok:
            break
    print('SUMMARY', variant, name, f'routed at placement {len(res)}' if True in res
          else f'no routing in {len(res)} placements (K={K})', flush=True)
