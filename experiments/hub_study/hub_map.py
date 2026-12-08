"""Hub arrangement study: score PE arrangements with the compiler mapper
(RTL repo docs/HUB_PLACEMENT.md).

  python3 experiments/hub_study/hub_map.py OUT.json [--combos DIR] [--jobs N] [--tries T] [--only NAME,...]

Every arrangement keeps edge-io revision D's resources (3 logic, 7 timers,
4 shifters, 1 CRC that is the word port, 3 edge io units, 12 chip pins)
and the eight 2 x 2 window switches, and only moves kinds between grid
positions. Hard rule (mesh.v): a shifter directly east or west of the CRC.
Each program of the corpus (the fabric singles plus arch_study/combos3,
1,000 two- and three-protocol programs) is lowered, pin-assigned, placed
and routed as build.py would (edge_map.one's path). Per arrangement:
programs mapped, failures by class, and for the mapped ones the placer's
wirelength, route hops, and grid distances (Chebyshev, in cells) of every
connection between two cells and of every used cell to the CRC.
"""
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'backend'))
sys.path.insert(0, str(HERE.parent / 'arch_study'))

from edge_map import SINGLES, source                                   # noqa: E402
from build import plan, model_ir, FRONTEND                              # noqa: E402
from lowering.frontend import lower, LowerError                         # noqa: E402
from lowering.parallel import expand                                    # noqa: E402
from mapping.router import MapError, compile_designs                    # noqa: E402
from hardware.edge_targets import _finish, WINDOWS, CANDIDATE4         # noqa: E402
from hardware.architecture import make_contract                         # noqa: E402
from hardware.chip_pins import assign_pins, PinError                    # noqa: E402

TODAY = [k if k != 'io' else 'timer' for k in CANDIDATE4]               # revision D
L, T, S, C = 'logic', 'timer', 'shifter', 'crc'
ARRANGEMENTS = {
    'today': TODAY,
    # CRC at the centre (cell 7), shifters around it (E/W linked), logic
    # and timers outward; SRAMs would sit under the centre column.
    'hub': [L, T, S, T, L,
            T, S, C, S, T,
            T, L, S, T, T],
    # The same, logic kept together on the top row's ends and centre bottom.
    'hub_b': [L, T, S, T, L,
              T, S, C, S, T,
              T, T, S, L, T],
    # Hub with the four shifters on the centre row and column only.
    'hub_row': [T, L, S, L, T,
                S, S, C, S, T,
                T, T, T, L, T],
}


def contract_of(name):
    kinds = ARRANGEMENTS[name]
    c = _finish(make_contract(3, 5, kinds, [1] * 15, kinds.index(C), f'mesh_3x5_edgeio_d_{name}', actor=True,
                              merged_tc=True, edge_io=3,
                              group={'w': 2, 'h': 2, 'T': 2, 'split': 1, 'overlap': True, 'cells': WINDOWS}))
    c['chip_pins'] = {'bidir': 4, 'split': 4}
    return c, kinds


def cheb(a, b):
    return max(abs(a // 5 - b // 5), abs(a % 5 - b % 5))


def one(args):
    name, src, tries = args
    contract, kinds = contract_of(name)
    crc = kinds.index(C)
    t0 = time.time()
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
        cells = sorted(set(int(c) for c in r['binding'].values() if isinstance(c, int) and c < 15))
        links = []                      # grid distance of every (driving cell, reading cell) pair
        for net, edges in r['routed']['trees'].items():
            srcs = {n[1] for e in edges for n in e if n[0] == 'opin' and n[1] < 15}
            dsts = {n[1] for e in edges for n in e if n[0] == 'ipin' and n[1] < 15}
            links += [cheb(a, b) for a in srcs for b in dsts if a != b]
        return dict(ok=True, s=round(time.time() - t0, 1), hops=r['max_hops'], wl=r['wirelength'],
                    cells=cells, to_crc=[cheb(c, crc) for c in cells], links=links)
    except (LowerError, MapError, PinError) as e:
        return dict(ok=False, cls=getattr(e, 'cls', 'lower'), why=str(e)[:160], s=round(time.time() - t0, 1))
    except Exception as e:                       # noqa: BLE001 - recorded, not hidden
        return dict(ok=False, cls='error', why=f'{type(e).__name__}: {e}'[:160])


def main():
    out = Path(sys.argv[1])
    arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    combos = arg('--combos', None)
    jobs, tries = int(arg('--jobs', 32)), int(arg('--tries', 60))
    names = arg('--only', ','.join(ARRANGEMENTS)).split(',')
    progs = {n: str(source(n)) for n in SINGLES}
    if combos:
        progs.update({p.stem: str(p) for p in sorted(Path(combos).glob('*.spt'))})
    work = [(a, src, tries) for a in names for src in progs.values()]
    keys = [(a, n) for a in names for n in progs]
    with ProcessPoolExecutor(jobs) as ex:
        results = list(ex.map(one, work, chunksize=4))
    res = {}
    for (a, n), r in zip(keys, results):
        res.setdefault(a, {})[n] = r
    summary = {}
    for a, rs in res.items():
        ok = [r for r in rs.values() if r['ok']]
        links = [x for r in ok for x in r['links']]
        crc = [x for r in ok for x in r['to_crc']]
        summary[a] = dict(kinds=ARRANGEMENTS[a], mapped=len(ok), programs=len(rs),
                          failures=dict(Counter(r['cls'] for r in rs.values() if not r['ok'])),
                          mean_link_cells=round(sum(links) / max(1, len(links)), 3),
                          max_link_cells=max(links, default=0),
                          mean_to_crc=round(sum(crc) / max(1, len(crc)), 3),
                          mean_hops=round(sum(r['hops'] for r in ok) / max(1, len(ok)), 3),
                          hops=dict(Counter(r['hops'] for r in ok)),
                          mean_wirelength=round(sum(r['wl'] for r in ok) / max(1, len(ok)), 2))
    base = res.get('today')
    if base:
        for a, rs in res.items():
            summary[a]['gained'] = sorted(n for n in rs if rs[n]['ok'] and not base[n]['ok'])
            summary[a]['lost'] = sorted(n for n in rs if base[n]['ok'] and not rs[n]['ok'])
    json.dump(dict(summary=summary, results=res, tries=tries), open(out, 'w'), indent=1)
    for a, s in summary.items():
        print(f"{a}: mapped {s['mapped']}/{s['programs']} failures {s['failures']} | link {s['mean_link_cells']} "
              f"(max {s['max_link_cells']}) | to CRC {s['mean_to_crc']} | hops {s['mean_hops']} | "
              f"wl {s['mean_wirelength']} | gained {len(s.get('gained', []))} lost {len(s.get('lost', []))}")


if __name__ == '__main__':
    main()
