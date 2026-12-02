# Route with PathFinder, fall back to the exact router; then emit, pack and run the
# compiler's independent checker (fabric_map.check) on the variant contract.
import sys, copy
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend')); sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from sweep import design_of, CON
from hardware.architecture import RRG
from mapping.router import Netlist, Placement, Problem, candidates, route, emit, tile_config, pack, check, route_hops, MapError
from fabric_corpus import MUST_COMPILE_LOGIC
from exact import exact
T = int(sys.argv[1]); names = sys.argv[2:] or sorted(MUST_COMPILE_LOGIC)
con = copy.deepcopy(CON); con['layout']['tracks'] = T; con['encoding']['turn_split'] = {4: 2, 3: 2, 2: 1}[T]
rrg = RRG(con); ok_all = 0
for name in names:
    d = design_of(name); nl = Netlist([d]); pl = Placement(rrg, nl); how = None
    N = 20; done = False
    for i, (binding, wl, src) in enumerate(candidates(pl, 20, 4000, 3000)):
        if i >= N: break
        prob = Problem(rrg, nl, pl, binding)
        try:
            routed = route(rrg, prob); how = 'pathfinder'
        except MapError:
            ok, routed = exact(rrg, prob.nets, K=10, model=True)
            if not ok: continue
            how = 'exact'
        fields = emit(rrg, prob, routed); tiles, wn = tile_config(rrg, nl, pl, binding)
        bits = pack(rrg, fields, tiles, wn)
        problems = check(con, nl, prob, bits)
        print(name, how, f'placement {i+1}', 'hops', route_hops(routed)[0], 'CHECK', 'PASS' if not problems else problems[:2], flush=True)
        ok_all += not problems; done = True
        break
    if not done:
        print(name, f'UNSAT on the {N} best placements (exact, K=10): likely resource limit', flush=True)
print(f'mesh_T{T}: {ok_all}/{len(names)} routed and checked')
