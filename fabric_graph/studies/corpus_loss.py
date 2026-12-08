"""Zero-loss check of switch fabrics on the whole corpus (user rule,
2026-12-08: a switch fabric may lose no program the chip routes today).

Every corpus program (the fabric singles plus arch_study/combos3, 1,029)
is mapped on the chip's contract (edge-io revision D, window fabric) as
build.py would. For each one that maps, its connections (PE local ->
PE sink, from the routed trees; edge io events stay direct) are routed
on each switch fabric graph at the same placement. A fabric passes only
if every program routes.

  python3 -m fabric_graph.studies.corpus_loss OUT.json COMBOS_DIR [--jobs N] [--tries T]
  (in the librelane container, as experiments/hub_study/run_hub.sbatch)
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'experiments/arch_study'))
sys.path.insert(0, str(ROOT))

FABRICS = {
    '8 switches (chip)': ('switch_grid', {}),
    '15 corners 3/2/6': ('tiled', dict(t_h=3, t_v=2, p=6, reads='corners')),
    '15 corners 3/2/8': ('tiled', dict(t_h=3, t_v=2, p=8, reads='corners')),
    '15 corners 4/2/6': ('tiled', dict(t_h=4, t_v=2, p=6, reads='corners')),
}


def graphs():
    from fabric_graph import switch_grid, tiled
    mods = {'switch_grid': switch_grid, 'tiled': tiled}
    return {n: mods[m].build(**kw) for n, (m, kw) in FABRICS.items()}


def connections(src, tries):
    """The program's nets on the chip contract: {(cell, k): {(cell, s)}}."""
    from edge_map import one as _unused   # noqa: F401  (same import path as edge_map)
    from build import plan, model_ir, FRONTEND
    from lowering.frontend import lower, LowerError
    from lowering.parallel import expand
    from mapping.router import MapError, compile_designs
    from hardware.edge_targets import edge_io_d
    from hardware.chip_pins import assign_pins, PinError
    contract = edge_io_d()
    try:
        p = plan(FRONTEND, src)
        ir = model_ir(FRONTEND, src)
        ir, _ = expand(ir, FRONTEND)
        static = all(c['contexts'] == 1 for c in contract['cells'])
        design = lower(ir, Path(src).stem, p['pins'], contract, static_control=static)
        assign_pins(design, p['pins'], contract['chip_pins'])
        try:
            r = compile_designs(contract, [design], tries=tries, extra_tries=0)
        except MapError:
            design = lower(ir, Path(src).stem, p['pins'], contract, prefer_lut=True, static_control=static)
            assign_pins(design, p['pins'], contract['chip_pins'])
            r = compile_designs(contract, [design], tries=tries, extra_tries=0)
    except (LowerError, MapError, PinError) as e:
        return None, getattr(e, 'cls', 'lower')
    nets = defaultdict(set)
    for edges in r['routed']['trees'].values():
        srcs = {n for e in edges for n in e if n[0] == 'opin'}
        dsts = {n for e in edges for n in e if n[0] == 'ipin' and n[1] < 15}
        for s in srcs:
            nets[(s[1], s[2])] |= {(d[1], d[2]) for d in dsts}
    return {f'{k[0]}/{k[1]}': sorted(f'{c}/{s}' for c, s in v) for k, v in nets.items()}, 'ok'


def one(args):
    name, src, tries = args
    nets, how = connections(src, tries)
    if nets is None:
        return name, dict(mapped=False, cls=how)
    from fabric_graph.route import route
    out = dict(mapped=True)
    for fname, g in graphs().items():
        gn = {}
        for k, sinks in nets.items():
            c, l = map(int, k.split('/'))
            srcn = ('local', c, l) if c < 15 else ('edge', c - 15, l)
            if srcn[0] == 'edge':
                continue                      # edge io events reach every sink directly
            gn[srcn] = {('sink', *map(int, x.split('/'))) for x in sinks}
        out[fname] = route(g, gn) is not None
    return name, out


def main():
    from edge_map import SINGLES, source
    out = Path(sys.argv[1])
    combos = Path(sys.argv[2])
    arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    jobs, tries = int(arg('--jobs', 32)), int(arg('--tries', 60))
    progs = {n: str(source(n)) for n in SINGLES}
    progs.update({p.stem: str(p) for p in sorted(combos.glob('*.spt'))})
    with ProcessPoolExecutor(jobs) as ex:
        res = dict(ex.map(one, [(n, s, tries) for n, s in progs.items()], chunksize=2))
    mapped = [n for n, r in res.items() if r['mapped']]
    summary = {'programs': len(res), 'mapped_on_chip': len(mapped)}
    for f in FABRICS:
        lost = sorted(n for n in mapped if not res[n][f])
        summary[f] = dict(routed=len(mapped) - len(lost), lost=lost)
        print(f"{f}: {len(mapped) - len(lost)}/{len(mapped)} routed; lost {lost[:8]}", flush=True)
    json.dump(dict(summary=summary, results=res, tries=tries), open(out, 'w'), indent=1)


if __name__ == '__main__':
    main()
