"""Stream-port demand of the held-out combination family (README.md, word
network): which streams the A3H lowering gives the autonomous reader and
writer, which fall back to host-paced holding/receive registers, and how
fast each must run. Then the same with one reader/writer pair per bank
(2 readers, 2 writers): the first two transmit and the first two receive
streams are autonomous.

  python3 arch_study/streams_demand.py [N] [seed]
"""
import json, random, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'heldout'))
from build import plan, model_ir, FRONTEND
from lowering.frontend import lower, LowerError
from variants import A3H, variants
from mapping.router import Netlist, Placement, MapError
RRG0 = variants()['A3H']
import combo_family as cf

HOSTS = {'fast host (80 clk/byte)': 80, 'MCU host (400)': 400, 'bit-banged host (2000)': 2000}


def byte_period(p):
    """Clocks per byte a part needs at its line rate."""
    if p['kind'] == 'spi':
        return 2 * p['half'] * 8
    return p['bit'] * (2 + p['bits'] + (p['parity'] != 'none'))


def streams_of(s):
    """[(part index, 'tx'|'rx', clocks per byte, via)] in program order."""
    out = []
    for i, p in enumerate(s['parts']):
        if p['kind'] == 'spi':
            out += [(i, 'tx', byte_period(p), True), (i, 'rx', byte_period(p), True)]
        else:
            if p['dir'] in ('tx', 'full'):
                out.append((i, 'tx', byte_period(p), False))
            if p['dir'] in ('rx', 'full'):
                out.append((i, 'rx', byte_period(p), False))
    return out


def autonomous(streams, readers, writers):
    """The lowering's order: `via` streams first, then program order."""
    paced = []
    for d, n in (('tx', readers), ('rx', writers)):
        mine = [x for x in streams if x[1] == d]
        mine = [x for x in mine if x[3]] + [x for x in mine if not x[3]]
        paced += mine[n:]
    return paced


def main():
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 11)
    seen, rows = set(), []
    tmp = Path(tempfile.mkdtemp())
    while len(rows) < N:
        s = cf.sample(rng)
        nm = cf.name(s)
        if nm in seen:
            continue
        seen.add(nm)
        src = tmp / f'{nm}.spt'
        src.write_text(cf.program(s, rng))
        try:
            p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
            d = lower(ir, src.stem, p['pins'], A3H, static_control=True)
            Placement(RRG0, Netlist([d]))        # counts PEs per kind (MapError 'resources')
            fits, why = True, ''
        except (LowerError, MapError) as e:
            fits, why = False, str(e)[:90]
        st = streams_of(s)
        rows.append(dict(name=nm, fits=fits, why=why, streams=st,
                         held_1r1w=[(i, d, bp) for i, d, bp, _ in autonomous(st, 1, 1)],
                         held_2r2w=[(i, d, bp) for i, d, bp, _ in autonomous(st, 2, 2)]))
    fit = [r for r in rows if r['fits']]
    print(f'{len(rows)} combinations, {len(fit)} fit A3H PEs (shifters, timers, I/O); among those:')
    for k in ('held_1r1w', 'held_2r2w'):
        anyh = sum(1 for r in fit if r[k])
        print(f'  {k}: {anyh} need a host-paced stream; host-paced streams {sum(len(r[k]) for r in fit)}')
        for h, H in HOSTS.items():
            bad = sum(1 for r in fit if any(bp < H for _, _, bp in r[k]))
            print(f'      {h:26s}: {bad:3d} have a host-paced stream faster than the host ({len(fit) - bad} run)')
    json.dump(rows, open(Path(__file__).resolve().parent / 'streams_demand.json', 'w'), indent=1)


if __name__ == '__main__':
    main()
