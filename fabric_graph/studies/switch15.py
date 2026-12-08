"""Study: 15 switches, one per PE at its bottom-right corner (tiled.py),
against the chip's 8 interior switches (switch_grid.py), on the 82
compiled switch-grid programs at their placement. All segments length 1.

Judged on routability, sink-list width (selector limit: 60 entries + 2
constants in 6 bits), max mux depth, routing mux area (model fitted to
IHP synthesis: 12.5 um2 per mux input + 30.84 um2 per configuration
latch), configuration bits, and estimated worst connection delay
(per-edge-kind medians from tools/sta/edges.sh).

  python3 -m fabric_graph.studies.switch15 RTL_REPO DELAYS.json
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

from .. import switch_grid, tiled
from ..route import nets_of, paths, route
from .length_mix import kind_delays, load

A_IN, A_LAT = 12.5, 30.84


def area(g) -> float:
    tot = 0.0
    for n, f in g.nodes.items():
        if f is not None:
            k = len(g.preds[n])
            tot += k * A_IN + max(1, math.ceil(math.log2(max(k, 2)))) * A_LAT
    return tot


def main():
    rtl, delays = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())['nom_slow_1p08V_125C']
    med = kind_delays(delays)
    reorg = rtl / 'experiments/grid_fabric/reorg'
    images = sorted(p for d in ('compiled_sw', 'compiled_nibble_sw') for p in (reorg / d).glob('*.hex'))
    chip = switch_grid.build()
    nets = {p: nets_of(chip, load(p)) for p in images}
    variants = [('8 switches (chip)', chip)]
    for reads in ('corners', 'own'):
        for th, tv, p in ((3, 2, 6), (2, 2, 4), (2, 1, 4), (3, 2, 4)):
            variants.append((f'15, {reads}, T_h={th} T_v={tv} P={p}', tiled.build(th, tv, p, reads)))
    base_area = area(chip)
    for name, g in variants:
        widths = [len(g.preds[n]) for n in g.nodes if n[0] == 'sink']
        fails, depth, worst, hops = [], 0, (0.0, ''), []
        for prog, n in nets.items():
            trees = route(g, n)
            if trees is None:
                fails.append(prog.name.split('.')[0] + ('/nibble' if 'nibble' in prog.parent.name else ''))
                continue
            for src, sink, path in paths(trees):
                muxes = sum(1 for x in path if x[0] in ('track', 'cb', 'sink'))
                depth = max(depth, muxes)
                hops.append(muxes)
                t = sum(med.get((a[0], b[0]), 1.0) for a, b in zip(path, path[1:]))
                if t > worst[0]:
                    worst = (t, prog.name.split('.')[0])
        a = area(g)
        cfg = sum(f.width for f in g.nodes.values() if f is not None)
        print(f"{name}: routes {len(nets) - len(fails)}/{len(nets)} {fails[:4] or ''} "
              f"| sink list {min(widths) - 2}-{max(widths) - 2} | depth {depth} (mean {statistics.mean(hops) if hops else 0:.2f}) "
              f"| est. worst {worst[0]:.2f} ns ({worst[1]}) | mux area {a / 1000:.0f}k ({a / base_area - 1:+.0%}) | cfg bits {cfg}",
              flush=True)


if __name__ == '__main__':
    main()
