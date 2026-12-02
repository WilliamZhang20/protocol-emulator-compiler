import sys, json, math, time
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from pathlib import Path
import sys as _target_sys
import pathlib as _target_path
_target_sys.path.insert(0, str(_target_path.Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
from hardware.architecture import RRG
from build import plan, model_ir, FRONTEND
from lowering.frontend import lower
from mapping.router import Netlist, Placement, Problem, route, candidates, MapError, compile_designs
from fabric_corpus import MUST_COMPILE_LOGIC, EXAMPLES
from cluster_rrg import ClusterRRG, mesh_selectors

CON = next(c for c in logic_meshes() if c['name'] == 'mesh_3x5_A3B')
SRCS = {p.stem: p for p in sorted(EXAMPLES.glob('*.spt')) + sorted(EXAMPLES.glob('fabric/*.spt'))}


def design_of(name):
    src = SRCS[name]
    p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
    d = lower(ir, src.stem, p['pins'], CON, static_control=True)
    try:
        compile_designs(CON, [d])
    except MapError:
        d = lower(ir, src.stem, p['pins'], CON, prefer_lut=True, static_control=True)
    return d


def path_metrics(rrg, sel, routed, wire_len):
    """Worst sink: (mux levels, wire pitches, wire hops) along its route."""
    worst = (0, 0, 0)
    for name, edges in routed['trees'].items():
        parent = {b: a for a, b in edges}
        for b in parent:
            if b[0] != 'ipin':
                continue
            lv = wl = hp = 0; n = b
            while n in parent:
                if n in sel:
                    lv += math.log2(sel[n])
                if n[0] in ('track', 'direct'):
                    wl += wire_len(n); hp += 1
                n = parent[n]
            worst = max(worst, (round(lv, 1), round(wl, 1), hp))
    return worst


def run(variant, rrg, sel, wire_len, designs, tries=400):
    res = {}
    base = RRG(CON)
    for name, d in designs.items():
        nl = Netlist([d]); pl = Placement(base, nl)
        out = None; n = 0; last = None
        for binding, wl, how in candidates(pl, 20, 4000, 3000):
            n += 1
            if n > tries:
                break
            try:
                prob = Problem(base, nl, pl, binding)
                assert not prob.needs_x, 'mux nets in a static program'
                routed = route(rrg, prob)
            except MapError as e:
                last = str(e)[:80]
                continue
            used = {b for es in routed['trees'].values() for _, b in es if b[0] in ('track', 'direct')}
            out = dict(ok=True, tried=n, wires=len(used), worst=path_metrics(rrg, sel, routed, wire_len))
            break
        res[name] = out or dict(ok=False, tried=min(n, tries), last=last)
        print(variant, name, res[name], flush=True)
    return res


if __name__ == '__main__':
    names = sorted(MUST_COMPILE_LOGIC)
    designs = {n: design_of(n) for n in names}
    variants = {}
    base = RRG(CON)
    variants['mesh_T4'] = (base, mesh_selectors(base), lambda n: 1.0)
    import copy
    for T, split in [(3, 2), (2, 1)]:
        c2 = copy.deepcopy(CON); c2['layout']['tracks'] = T; c2['encoding']['turn_split'] = split
        r = RRG(c2)
        sel = {n: (8 if n[0] == 'track' else 2 + 4 + 4 * T) for n in r.into if n[0] in ('track', 'ipin')}
        variants[f'mesh_T{T}'] = (r, sel, lambda n: 1.0)
    for gw, gh, T in [(2, 2, 4), (2, 2, 3), (2, 2, 2), (2, 1, 4), (2, 1, 2), (1, 2, 2)]:
        r = ClusterRRG(CON, gw, gh, T)
        wl = (lambda r: (lambda n: abs(r.gcenter(n[1])[0] - r.gcenter(n[2])[0]) + abs(r.gcenter(n[1])[1] - r.gcenter(n[2])[1])))(r)
        variants[f'g{gw}x{gh}_T{T}'] = (r, r.sel, wl)
    # Hybrid: 2x2 groups with T wires plus one direct link each way between
    # every pair of edge-adjacent PEs in different groups.
    for T in (2, 3):
        r0 = ClusterRRG(CON, 2, 2, T)
        pairs = []
        for c in range(r0.n):
            for d in ('east', 'south'):
                nb = r0.neighbour(c, d)
                if nb is not None and r0.group[nb] != r0.group[c]:
                    pairs.append((c, nb))
        r = ClusterRRG(CON, 2, 2, T, direct=pairs)
        wl = (lambda r: (lambda n: 1.0 if n[0] == 'direct' else abs(r.gcenter(n[1])[0] - r.gcenter(n[2])[0]) + abs(r.gcenter(n[1])[1] - r.gcenter(n[2])[1])))(r)
        variants[f'g2x2_T{T}_direct'] = (r, r.sel, wl)
    for T, split in [(3, 1), (3, 2), (4, 2)]:
        r = ClusterRRG(CON, 2, 2, T, split=split)
        wl = (lambda r: (lambda n: abs(r.gcenter(n[1])[0] - r.gcenter(n[2])[0]) + abs(r.gcenter(n[1])[1] - r.gcenter(n[2])[1])))(r)
        variants[f'g2x2_T{T}_dag{split}'] = (r, r.sel, wl)
    which = sys.argv[1:] or list(variants)
    allres = {}
    for v in which:
        rrg, sel, wl = variants[v]
        allres[v] = run(v, rrg, sel, wl, designs)
    json.dump(allres, open(f'sweep_{"_".join(which) if sys.argv[1:] else "all"}.json', 'w'), indent=1)
