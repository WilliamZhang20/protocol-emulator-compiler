"""Where each mesh cell was placed on a GDS run (ARCH_POLISH.md step 1).

  python3 arch_study/place_cells.py RUN_DIR [OUT.json]

RUN_DIR is an unpacked GDS_logs artifact's runs/wokwi. Synthesis flattens
the design, but flop output nets keep their hierarchical names; every
instance with a pin on a net naming `fabric.fabric.cl[N]` is attributed to
cell N (and `memory.rowR_colC`, `words`, `store` to those blocks). Prints
each block's instance count, centroid and spread (µm), the pairwise centroid
distances between cells, and an ASCII map of the die.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

BLOCK_RE = [(re.compile(r'fabric\.fabric\.cl\[(\d+)\]'), lambda m: f'cl{int(m.group(1))}'),
            (re.compile(r'fabric\.memory\.(row\d+_col\d+)'), lambda m: f'mem_{m.group(1)}'),
            (re.compile(r'fabric\.fabric\.words'), lambda m: 'words'),
            (re.compile(r'\bstore\.'), lambda m: 'store')]


def blocks_of_nets(nl_text):
    """instance -> Counter of blocks over its connected net names."""
    inst = defaultdict(lambda: defaultdict(int))
    for m in re.finditer(r'^\s*(sg13\S+|RM_\S+)\s+(\\\S+|\S+)\s*\((.*?)\);', nl_text, re.S | re.M):
        name = m.group(2).lstrip('\\')
        for net in re.findall(r'\.\w+\(\s*\\?([^\s()]+)', m.group(3)):
            for rx, tag in BLOCK_RE:
                mm = rx.search(net)
                if mm:
                    inst[name][tag(mm)] += 1
                    break
    return inst


def placements(def_text):
    """instance -> (x, y) in µm, from the DEF COMPONENTS section."""
    unit = int(re.search(r'UNITS DISTANCE MICRONS (\d+)', def_text).group(1))
    comp = def_text.split('COMPONENTS', 1)[1].split('END COMPONENTS', 1)[0]
    out = {}
    for m in re.finditer(r'-\s+(\S+)\s+\S+.*?\+\s+(?:PLACED|FIXED|FIRM)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)', comp, re.S):
        out[m.group(1).replace('\\', '')] = (int(m.group(2)) / unit, int(m.group(3)) / unit)
    return out


def main(run, out=None):
    run = Path(run)
    nl = next((run / 'final' / 'nl').glob('*.nl.v')).read_text()
    df = next((run / 'final' / 'def').glob('*.def')).read_text()
    pos = placements(df)
    owner = blocks_of_nets(nl)
    pts = defaultdict(list)
    for name, tags in owner.items():
        b = max(tags, key=tags.get)
        if name in pos:
            pts[b].append(pos[name])
    res = {}
    for b, ps in sorted(pts.items(), key=lambda kv: (len(kv[0]), kv[0])):
        xs = sorted(p[0] for p in ps); ys = sorted(p[1] for p in ps)
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        spread = sum(abs(x - cx) + abs(y - cy) for x, y in ps) / len(ps)
        res[b] = dict(n=len(ps), x=round(cx, 1), y=round(cy, 1), spread=round(spread, 1),
                      x10=round(xs[len(xs) // 10], 1), x90=round(xs[9 * len(xs) // 10], 1),
                      y10=round(ys[len(ys) // 10], 1), y90=round(ys[9 * len(ys) // 10], 1))
    for b, r in res.items():
        print(f"{b:16s} n={r['n']:6d} centre ({r['x']:7.1f},{r['y']:6.1f}) mean |d| {r['spread']:6.1f}  "
              f"x10-90 {r['x10']:.0f}-{r['x90']:.0f} y10-90 {r['y10']:.0f}-{r['y90']:.0f}")
    W, H = 1724, 711
    grid = [[' '] * 72 for _ in range(18)]
    for b, r in res.items():
        tag = b.replace('cl', '').replace('mem_row2_', 'M').replace('words', 'W').replace('store', 'S')[:3]
        gx = min(71, int(r['x'] / W * 72)); gy = min(17, int((H - r['y']) / H * 18))
        for i, ch in enumerate(tag):
            if gx + i < 72:
                grid[gy][gx + i] = ch
    print('+' + '-' * 72 + '+')
    for row in grid:
        print('|' + ''.join(row) + '|')
    print('+' + '-' * 72 + '+')
    if out:
        json.dump(res, open(out, 'w'), indent=1)
    return res


if __name__ == '__main__':
    main(*sys.argv[1:])
