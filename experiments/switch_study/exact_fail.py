# Exact check of PathFinder failures: variant, program, first N annealed placements.
import sys, copy, json
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend')); sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from sweep import design_of, CON
from hardware.architecture import RRG
from mapping.router import Netlist, Placement, Problem, candidates
from cluster_rrg import ClusterRRG
from exact import exact

def graph(v):
    if v.startswith('mesh_T'):
        T = int(v[-1]); c2 = copy.deepcopy(CON); c2['layout']['tracks'] = T; c2['encoding']['turn_split'] = {4: 2, 3: 2, 2: 1}[T]
        return RRG(c2)
    g, t = v[1:].split('_T'); gw, gh = map(int, g.split('x'))
    return ClusterRRG(CON, gw, gh, int(t))

variant, N, K = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
base = RRG(CON); rrg = graph(variant)
for name in sys.argv[4:]:
    d = design_of(name); nl = Netlist([d]); pl = Placement(base, nl)
    res = []
    for i, (binding, wl, how) in enumerate(candidates(pl, 20, 4000, 3000)):
        if i >= N: break
        prob = Problem(base, nl, pl, binding)
        ok, msg = exact(rrg, prob.nets, K=K)
        res.append(ok)
        print(variant, name, how, wl, ok, msg, flush=True)
        if ok: break
    print('SUMMARY', variant, name, 'routable placement found' if True in res else f'no routing in {len(res)} placements (K={K})', flush=True)
