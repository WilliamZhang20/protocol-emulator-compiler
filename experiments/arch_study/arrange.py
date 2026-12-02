"""Cell-arrangement sweep on the window switches (ARCH_POLISH.md step 2).

  python3 arch_study/arrange.py search          # anneal arrangements on the census demand (fast proxy)
  python3 arch_study/arrange.py map [NAME ...]  # map the 239 programs on each candidate

Every candidate keeps A3H's resources (3 shifters, 3 logic, 2 io, 6 merged
timer/counters, 1 CRC that is the word port) and the eight 2 x 2 window
switches (T = 2), and only moves kinds between grid positions. Hard rule:
a shifter directly west or east of the CRC (a linked CRC reads its shifter
through that neighbour link).

The proxy scores an arrangement by the census demand (census.py): for the
frequent pairs, how far each shifter is from its own timer/counter and from
an io, and how far each io is from a timer/counter, in grid steps (what
wire length becomes once each cell is held in its own placement region).
The mapper then decides: programs mapped, window distance and grid
distance of every link, route hops, placement tries, cell use.
"""
import itertools
import json
import random
import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware.architecture import make_contract, PAD_TO_SAMPLE
from groups_rrg import GroupsRRG
from variants import A3H, WINDOWS

HERE = Path(__file__).resolve().parent
R, C = 3, 5
SHORT = {'sh': 'shifter', 'lg': 'logic', 'io': 'io', 'tc': 'timer', 'crc': 'crc'}
A3H_KINDS = ['sh', 'lg', 'io', 'lg', 'tc',
             'sh', 'crc', 'sh', 'tc', 'io',
             'tc', 'tc', 'lg', 'tc', 'tc']
# Hand-made regular arrangements (grid rows top to bottom).
HAND = {
    # A shifter in every column but the CRC's, each over/under a timer; io
    # in the middle row next to them; logic in the corners.
    'cols': ['lg', 'sh', 'tc', 'sh', 'lg',
             'tc', 'io', 'crc', 'io', 'tc',
             'tc', 'tc', 'sh', 'tc', 'lg'],
    # Two sh-tc-io motifs either side of the CRC column, a third shifter
    # beside the CRC.
    'motif': ['tc', 'sh', 'lg', 'sh', 'tc',
              'io', 'tc', 'crc', 'sh', 'io',
              'lg', 'tc', 'tc', 'tc', 'lg'],
}


def rc(c):
    return divmod(c, C)


def grid(a, b):
    (ra, ca), (rb, cb) = rc(a), rc(b)
    return abs(ra - rb) + abs(ca - cb)


def legal(k):
    w = k.index('crc')
    r, c = rc(w)
    return any(0 <= c + d < C and k[w + d] == 'sh' for d in (-1, 1))


def proxy(k):
    """Grid steps a placer must cover for the census' frequent pairs, weighted
    by their link counts (census_all_windows_T2: sh-tc 1493, io-sh 919,
    io-tc 311): each shifter its own timer/counter (a matching), each
    shifter its nearest io, each io its nearest timer/counter."""
    sh = [i for i, x in enumerate(k) if x == 'sh']
    tc = [i for i, x in enumerate(k) if x == 'tc']
    io = [i for i, x in enumerate(k) if x == 'io']
    match = min(sum(grid(s, t) for s, t in zip(sh, p)) for p in itertools.permutations(tc, len(sh)))
    sh_io = sum(min(grid(s, i) for i in io) for s in sh)
    io_tc = sum(min(grid(i, t) for t in tc) for i in io)
    return 1493 * match / len(sh) + 919 * sh_io / len(sh) + 311 * io_tc / len(io)


def search(n=20000, seed=1, keep=6):
    rng = random.Random(seed)
    best = {}
    for restart in range(8):
        k = A3H_KINDS[:]
        rng.shuffle(k)
        while not legal(k):
            rng.shuffle(k)
        cost = proxy(k); temp = 400.0
        for it in range(n):
            a, b = rng.sample(range(R * C), 2)
            if k[a] == k[b]:
                continue
            k[a], k[b] = k[b], k[a]
            if not legal(k):
                k[a], k[b] = k[b], k[a]; continue
            c2 = proxy(k)
            if c2 <= cost or rng.random() < pow(2.718, (cost - c2) / temp):
                cost = c2
                best.setdefault(tuple(k), cost)
            else:
                k[a], k[b] = k[b], k[a]
            temp *= 0.9997
    ranked = sorted(best.items(), key=lambda kv: kv[1])
    out, seen = [], set()
    for k, c in ranked:
        sig = canonical(k)
        if sig in seen:
            continue
        seen.add(sig); out.append((list(k), round(c)))
        if len(out) == keep:
            break
    return out


def canonical(k):
    """Mirror images (left-right, top-bottom) count once."""
    rows = [k[i * C:(i + 1) * C] for i in range(R)]
    forms = [rows, [r[::-1] for r in rows], rows[::-1], [r[::-1] for r in rows[::-1]]]
    return min(tuple(x for r in f for x in r) for f in forms)


def contract(kinds, name):
    ks = [SHORT[x] for x in kinds]
    c = make_contract(R, C, ks, [1] * 15, kinds.index('crc'), name, actor=True, merged_tc=True,
                      group=dict(A3H['layout']['group']))
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = dict(A3H['host'])
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return c


def rrg_of(kinds, name):
    return GroupsRRG(contract(kinds, name), WINDOWS, 2, 1, name=name)


def show(k):
    return '\n'.join('  ' + ' '.join(f'{x:>3s}' for x in k[r * C:(r + 1) * C]) for r in range(R))


def evaluate(kinds, name, ds):
    from census import census_one
    rrg = rrg_of(kinds, name)
    res = {n: census_one(rrg, [d]) for n, d in sorted(ds.items())}
    ok = [r for r in res.values() if r['ok']]
    links = [row for r in ok for row in r['links'] if row['cells'][0] != row['cells'][1]]
    by = {}
    for row in links:
        by.setdefault('-'.join(row['kinds']), []).append(grid(*row['cells']))
    use = Counter()
    for r in ok:
        for c, n in r['cells'].items():
            use[int(c)] += n
    fails = Counter(r['cls'] for r in res.values() if not r['ok'])
    return dict(name=name, kinds=kinds, proxy=round(proxy(kinds)), programs=len(res), mapped=len(ok),
                failures=dict(fails), failed=[n for n, r in res.items() if not r['ok']],
                mean_window=round(sum(r['dist'] for r in links) / len(links), 3),
                mean_grid=round(sum(grid(*r['cells']) for r in links) / len(links), 3),
                grid_by_pair={k: round(sum(v) / len(v), 2) for k, v in sorted(by.items(), key=lambda kv: -len(kv[1]))},
                max_hops=Counter(r['hops'] for r in ok), mean_tries=round(sum(r['tried'] for r in ok) / len(ok), 2),
                cell_use={f'{c}:{kinds[c]}': use[c] for c in range(R * C)})


def candidates():
    cs = {'A3H': A3H_KINDS}
    cs.update(HAND)
    path = HERE / 'arrange_search.json'
    if path.exists():
        for i, (k, cost) in enumerate(json.load(open(path))):
            cs[f'anneal{i}'] = k
    return cs


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'search':
        for name, k in [('A3H', A3H_KINDS)] + list(HAND.items()):
            print(name, 'legal' if legal(k) else 'ILLEGAL', round(proxy(k))); print(show(k))
        found = search()
        json.dump(found, open(HERE / 'arrange_search.json', 'w'))
        for k, c in found:
            print('anneal', c); print(show(k))
    else:
        from sweep import designs, combo_designs
        ds = dict(designs()); ds.update(combo_designs(1000, 12, '2'))
        cs = candidates()
        names = sys.argv[2:] or list(cs)
        out = {}
        for n in names:
            out[n] = evaluate(cs[n], n, ds)
            r = out[n]
            print(n, f"proxy {r['proxy']} mapped {r['mapped']}/{r['programs']} window {r['mean_window']} "
                     f"grid {r['mean_grid']} tries {r['mean_tries']} {r['failures']}", flush=True)
            print(show(cs[n])); print('  ', r['grid_by_pair'])
        json.dump(out, open(HERE / f'arrange_map_{"_".join(names)}.json', 'w'), indent=1, default=dict)


# Die geometry of windows-edge (46652730724): SRAMs at x 2.88-150 and
# 1574-1721, so cell regions tile x 150-1574 in five columns and y 0-711 in
# three rows (row 0 at the top). Every chip pin is in the top-left strip
# (x 30-191, y 710); the stream reader/writer and word network sit bottom
# left by SRAM bank 0 (place_cells.py: words at (285, 77)).
X0, X1, H = 150.0, 1574.0, 711.0
PAD = (110.0, 710.0)
STREAM = (285.0, 77.0)


def centre(c, flip):
    r, col = rc(c)
    if flip & 1:
        col = C - 1 - col
    if flip & 2:
        r = R - 1 - r
    w = (X1 - X0) / C
    return (X0 + (col + 0.5) * w, H - (r + 0.5) * H / R)


def um(p, q):
    return abs(p[0] - q[0]) + abs(p[1] - q[1])


def physical(kinds, name, ds):
    """Per orientation (0 as drawn, 1 mirrored left-right, 2 top-bottom, 3
    both): mean link length (µm, region centres), mean io-to-pad length per
    io use, mean stream-shifter-to-stream-port length."""
    from census import census_one
    rrg = rrg_of(kinds, name)
    res = {n: census_one(rrg, [d]) for n, d in sorted(ds.items())}
    out = {}
    for flip in range(4):
        L = []; P = []; S = []
        for n, r in res.items():
            if not r['ok']:
                continue
            for row in r['links']:
                a, b = row['cells']
                if a != b:
                    L.append(um(centre(a, flip), centre(b, flip)))
            for c, k in r['cells'].items():
                if kinds[int(c)] == 'io':
                    P.append(um(centre(int(c), flip), PAD))
            d = ds[n]
            streams = sum(1 for t in d['tiles'].values() if t['kind'] == 'shifter' and (t.get('rx_port') or t.get('tx_port')))
            shc = sorted(int(c) for c in r['cells'] if kinds[int(c)] == 'sh')
            if streams and shc:
                S.append(sum(um(centre(c, flip), STREAM) for c in shc) / len(shc))
        out[flip] = dict(link_um=round(sum(L) / len(L)), pad_um=round(sum(P) / max(1, len(P))),
                         stream_um=round(sum(S) / max(1, len(S))), mapped=sum(r['ok'] for r in res.values()))
    return out
