"""Study: the length mix of the switch grid's horizontal wire segments.

Variants keep 3 tracks per direction and change how many switches each
spans: (1, 1, 1) is the chip; 1+2 mixes; (2, 2, 2) all length 2. A
length-2 track skips the switch it passes (no tap or turn there),
segments are truncated at the grid edge. Each variant is judged on the
82 compiled switch-grid programs at their placement:
  - routability (all nets routed, PathFinder),
  - maximum mux depth of any routed sink (muxes from local to sink),
  - estimated worst configured delay of a routed connection: per-edge
    delays measured by tools/sta/edges.sh (slow corner), a length-2 hop
    estimated as a length-1 track hop x L2_FACTOR (one more switch pitch
    of wire, one mux fewer than two hops).
No RTL change: a graph study.

  python3 -m fabric_graph.studies.length_mix RTL_REPO DELAYS.json
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

from .. import switch_grid
from ..graph import key
from ..route import nets_of, paths, route

VARIANTS = [(1, 1, 1), (1, 1, 2), (1, 2, 2), (2, 2, 2)]
L2_FACTOR = 1.5


def load(path: Path) -> int:
    words = [int(x, 16) for x in path.read_text().split()]
    return sum(w << (32 * i) for i, w in enumerate(words))


def kind_delays(table: dict) -> dict:
    """median measured delay per (src kind, dst kind)."""
    by = {}
    for k, v in table.items():
        a, b = k.split('|')
        by.setdefault((a.split('/')[0], b.split('/')[0]), []).append(v)
    return {k: statistics.median(v) for k, v in by.items()}


def main():
    rtl, delays = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())['nom_slow_1p08V_125C']
    med = kind_delays(delays)
    reorg = rtl / 'experiments/grid_fabric/reorg'
    images = sorted(p for d in ('compiled_sw', 'compiled_nibble_sw') for p in (reorg / d).glob('*.hex'))
    chip = switch_grid.build()
    nets = {p: nets_of(chip, load(p)) for p in images}
    rows = []
    for lengths in VARIANTS:
        g = switch_grid.build(lengths)

        def delay(e):
            if key(e) in delays and lengths == (1, 1, 1):
                return delays[key(e)]
            d = med.get((e.src[0], e.dst[0]), 1.0)
            if e.src[0] == 'track' and e.src[2] < 6:            # a horizontal track arriving
                col_from, col_to = e.src[1] % 4, e.dst[1] % 4
                if abs(col_from - col_to) == 2:
                    d *= L2_FACTOR
            return d
        fails, depth, worst, hops = [], 0, (0.0, ''), []
        for p, n in nets.items():
            trees = route(g, n)
            if trees is None:
                fails.append(p.name.split('.')[0] + ('/nibble' if 'nibble' in p.parent.name else ''))
                continue
            for src, sink, path in paths(trees):
                muxes = sum(1 for x in path if x[0] in ('track', 'cb', 'sink'))
                depth = max(depth, muxes)
                hops.append(muxes)
                es = [g.edge(a, b) for a, b in zip(path, path[1:])]
                t = sum(delay(e) for e in es)
                if t > worst[0]:
                    worst = (t, p.name.split('.')[0])
        nmux = sum(1 for n in g.nodes if n[0] in ('track', 'cb'))
        fanin = max(len(g.preds[n]) for n in g.nodes if n[0] in ('track', 'cb'))
        rows.append((lengths, len(nets) - len(fails), len(nets), fails, depth,
                     statistics.mean(hops) if hops else 0, worst, fanin, nmux))
        print(f"{''.join(map(str, lengths))}: routes {len(nets) - len(fails)}/{len(nets)} {fails or ''} "
              f"max mux depth {depth} (mean {statistics.mean(hops):.2f}) "
              f"est. worst connection {worst[0]:.2f} ns ({worst[1]}) widest switch mux {fanin}", flush=True)


if __name__ == '__main__':
    main()
