"""Exhaustive edge test of a fabric graph against a layout.

Every edge of the graph (constants aside) is set once: in round i each
multiplexer selects its i-th non-constant input (cyclically, so no node
is ever constant and every path can reach an endpoint), and each edge
whose index is i is checked in that round. A checker (RTL repo
tools/sta/edges.sh) fixes the round's selector fields by
set_case_analysis on the configuration latches, makes every anchor cell
output a path endpoint (set_max_delay -to), and for each edge finds the
path through the source's cell and to the destination's: the edge is in
the layout iff that path exists (the destination's selector blocks every
other input), and its delay is the arrival difference between the two.

    python3 -m fabric_graph.exhaustive OUT.json     (switch grid)
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import switch_grid
from .graph import Graph, key


def rounds(g: Graph):
    ins = {n: [e for e in g.preds[n] if e.src[0] != 'const'] for n, f in g.nodes.items() if f is not None}
    width = max(len(v) for v in ins.values())
    for i in range(width):
        fields, tested = [], []
        for n, lst in sorted(ins.items()):
            if not lst:
                continue
            e = lst[i % len(lst)]
            f = g.nodes[n]
            fields.append((f.lo, f.width, e.code))
            if i < len(lst):
                tested.append(e)
        yield fields, tested


def cases(g: Graph, anchor) -> dict:
    out, skipped = [], []
    for fields, tested in rounds(g):
        edges = []
        for e in tested:
            a, b = anchor(e.src), anchor(e.dst)
            if a is None or b is None:
                skipped.append(key(e))
            else:
                edges.append([a, b, key(e)])
        out.append({'fields': fields, 'edges': edges})
    return {'graph': g.name, 'rounds': out, 'unanchored': sorted(skipped)}


def main():
    g = switch_grid.build()
    data = cases(g, switch_grid.anchor)
    try:
        rev = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True,
                             cwd=Path(__file__).parent).stdout.strip()
    except OSError:
        rev = '?'
    data['source'] = f'protocol-emulator-compiler {rev} fabric_graph/exhaustive.py'
    Path(sys.argv[1]).write_text(json.dumps(data, indent=0))
    n = sum(len(r['edges']) for r in data['rounds'])
    print(f"{g.name}: {len(data['rounds'])} rounds, {n} edges to check, "
          f"{len(data['unanchored'])} unanchored (sinks no tile reads)")


if __name__ == '__main__':
    main()
