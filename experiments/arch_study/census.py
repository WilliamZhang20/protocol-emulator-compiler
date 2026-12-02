"""Functional-locality and bottleneck census of the window-switch chip
(ARCH_POLISH.md step 1).

  python3 arch_study/census.py [single|combos2|all] [VARIANT]   -> census_<mode>_<variant>.json

For every program (the chip's 29 single programs, and/or the held-out
combos2 sample) on the variant's routing graph (default windows_T2, the
built mesh_3x5_A3H_win): the logical links the placer tries to keep short
(producer block -> consumer block, Placement.links), by kind pair; the cells
the first routed placement binds them to, the logical (grid) distance and
route hops of each link; per-cell use; and every failure with its class.
Physical distances come from place_cells.py on a GDS run (census_report).
"""
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mapping.router import Netlist, Placement, Problem, route, candidates, MapError, route_hops
from sweep import designs, combo_designs, PROGRAMS
from variants import variants

HERE = Path(__file__).resolve().parent
# Kind names as the census reports them: the merged timer/counter PE is one
# kind ('tc'); io_out/io_drv are the I/O cell; fsm is a control actor
# (bound to a cell with contexts); '#wp' is the word port (memory).
KIND = {'timer': 'tc', 'counter': 'tc', 'io_out': 'io', 'io_drv': 'io', 'shifter': 'sh', 'crc': 'crc',
        'logic': 'lg', 'fsm': 'ctl'}


def kind(nl, b):
    return 'mem' if b == '#wp' else KIND[nl.blocks[b]['kind']]


def census_one(rrg, ds, tries=400):
    try:
        nl = Netlist(ds)
        pl = Placement(rrg, nl)
    except MapError as e:
        return dict(ok=False, cls=e.cls, why=str(e)[:160], tried=0, links=[])
    links = [(a, b) for a, b in pl.links if a != b]
    logical = Counter(tuple(sorted((kind(nl, a), kind(nl, b)))) for a, b in links)
    need = {KIND.get(k, k): v for k, v in pl.need.items() if v}
    n = 0; last = None; t0 = time.time()
    for binding, wl, how in candidates(pl, 20, 4000, 3000):
        n += 1
        if n > tries:
            break
        try:
            prob = Problem(rrg, nl, pl, binding)
            routed = route(rrg, prob)
        except MapError as e:
            last = e
            if e.cls == 'resources':
                break
            continue
        hops, _ = route_hops(routed)
        rows = []
        for a, b in links:
            ca, cb = pl.cell(binding, a), pl.cell(binding, b)
            rows.append(dict(kinds=sorted((kind(nl, a), kind(nl, b))), cells=[ca, cb], dist=rrg.manhattan(ca, cb)))
        cells = Counter(pl.cell(binding, b) for b in nl.blocks)
        tracks = {b for es in routed['trees'].values() for _, b in es if b[0] == 'track'}
        return dict(ok=True, tried=n, hops=hops, wires=len(tracks), need=need, logical=_kv(logical),
                    links=rows, cells=dict(cells), s=round(time.time() - t0, 1))
    return dict(ok=False, cls=last.cls if last else 'placement', why=str(last)[:160] if last else 'no placement',
                tried=min(n, tries), need=need, logical=_kv(logical), links=[])


def _kv(c):
    return {'-'.join(k): v for k, v in sorted(c.items())}


def summarise(res, rrg):
    """Kind-pair demand, grid distance, per-cell use, failures."""
    pair = defaultdict(lambda: dict(programs=0, links=0, dist=Counter()))
    use = Counter(); fails = Counter(); failed = []
    for name, r in res.items():
        for k, v in r.get('logical', {}).items():
            pair[k]['programs'] += 1; pair[k]['links'] += v
        for row in r['links']:
            pair['-'.join(row['kinds'])]['dist'][row['dist']] += 1
        for c, k in r.get('cells', {}).items():
            use[int(c)] += k
        if not r['ok']:
            fails[r['cls']] += 1; failed.append((name, r['cls'], r['why']))
    kinds = [rrg.kind(c) for c in range(rrg.n)]
    return dict(programs=len(res), mapped=sum(r['ok'] for r in res.values()), failures=dict(fails),
                failed=failed,
                pairs={k: dict(programs=v['programs'], links=v['links'],
                               mean_dist=round(sum(d * n for d, n in v['dist'].items()) / max(1, sum(v['dist'].values())), 2),
                               dist=dict(sorted(v['dist'].items())))
                       for k, v in sorted(pair.items(), key=lambda kv: -kv[1]['links'])},
                cell_use={f'{c}:{kinds[c]}': use[c] for c in range(rrg.n)},
                hops=dict(sorted(Counter(r['hops'] for r in res.values() if r['ok']).items())))


def demand(n=1000, seed=12):
    """Why held-out combinations do not fit: regenerate combos2's draw (same
    seed and order as sweep.combo_designs) and classify every rejection:
    lowering errors by message, and resource shortages by kind (the counts
    each needs over what A3H has)."""
    import random
    import tempfile
    sys.path.insert(0, str(HERE.parent / 'heldout'))
    import combo_family as cf
    from build import plan, model_ir, FRONTEND
    from lowering.frontend import lower, LowerError
    from variants import A3H
    rrg = variants()['A3H']
    rng = random.Random(seed); seen = set(); rows = []
    tmp = Path(tempfile.mkdtemp())
    while len(seen) < n:
        s = cf.sample(rng); nm = cf.name(s)
        if nm in seen:
            continue
        seen.add(nm)
        src = tmp / f'{nm}.spt'; src.write_text(cf.program(s, rng))
        row = dict(name=nm)
        try:
            p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
            d = lower(ir, src.stem, p['pins'], A3H, static_control=True)
            nl = Netlist([d])
            try:
                pl = Placement(rrg, nl); row.update(ok=True, need={KIND.get(k, k): v for k, v in pl.need.items() if v})
            except MapError as e:
                need = Counter(KIND.get(v['kind'], v['kind']) for v in nl.blocks.values())
                row.update(ok=False, cls=e.cls, why=str(e)[:160], need=dict(need))
        except (LowerError, Exception) as e:
            row.update(ok=False, cls='lower', why=f'{type(e).__name__}: {str(e)[:140]}')
        rows.append(row)
    short = Counter(); why = Counter()
    for r in rows:
        if r['ok']:
            continue
        if r['cls'] == 'resources':
            for part in r['why'].replace('not enough ', '').split(', '):
                short[part.split(' ')[0] if '(' not in part else 'timer+counter (merged)'] += 1
        else:
            why[re.sub(r"[\d'`][^ ]*", '#', r['why'])[:90]] += 1
    return dict(sampled=len(rows), fit=sum(r['ok'] for r in rows), short_by_kind=dict(short.most_common()),
                other=dict(why.most_common(15)), rows=rows)


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if mode == 'demand':
        r = demand()
        json.dump(r, open(HERE / 'census_demand_combos2.json', 'w'), indent=1)
        print(json.dumps({k: v for k, v in r.items() if k != 'rows'}, indent=1))
        sys.exit()
    vname = sys.argv[2] if len(sys.argv) > 2 else 'windows_T2'
    rrg = variants()[vname]
    ds = {}
    if mode in ('single', 'all'):
        ds.update(designs())
    if mode in ('combos2', 'all'):
        ds.update(combo_designs(1000, 12, '2'))
    res = {}
    for n in sorted(ds):
        res[n] = census_one(rrg, [ds[n]])
        print(n, res[n]['ok'], res[n].get('cls', ''), res[n].get('hops', ''), flush=True)
    out = HERE / f'census_{mode}_{vname}.json'
    json.dump(dict(variant=vname, summary=summarise(res, rrg), programs=res), open(out, 'w'), indent=1)
    print('wrote', out)
    print(json.dumps(summarise(res, rrg), indent=1)[:4000])


def physical(census_json, place_json):
    """Each logical link's physical centroid distance (µm, Manhattan) on a
    GDS run (place_cells.py output), by kind pair: the far pairs are the ones
    the window graph calls near but the placer put apart."""
    c = json.load(open(census_json)); pl = json.load(open(place_json))
    at = {int(k[2:]): (v['x'], v['y']) for k, v in pl.items() if k.startswith('cl')}
    by = defaultdict(list); cellpair = Counter()
    for r in c['programs'].values():
        for row in r['links']:
            a, b = row['cells']
            if a is None or b is None or a == b:
                continue
            d = abs(at[a][0] - at[b][0]) + abs(at[a][1] - at[b][1])
            by['-'.join(row['kinds'])].append(d); cellpair[tuple(sorted((a, b)))] += 1
    out = {k: dict(links=len(v), mean_um=round(sum(v) / len(v)), max_um=round(max(v)))
           for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))}
    top = [(f'{a}-{b}', n, round(abs(at[a][0] - at[b][0]) + abs(at[a][1] - at[b][1])))
           for (a, b), n in cellpair.most_common(25)]
    return dict(pairs=out, top_cell_pairs=top)
