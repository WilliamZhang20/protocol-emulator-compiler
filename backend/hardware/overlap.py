"""Overlapping group switches (arch_study/README.md: the 2 x 2 window
switches). The RTL is src/mesh.v GROUP=2 in the RTL repository; this module
is the compiler's routing graph (OverlapRRG), its encoding and an
independent decoder (OverlapSim) for fabric_map.check.

Encoding (the RTL implements the same text):
- Groups: layout['group']['cells'], a list of cell lists (each at most four
  cells, ascending); a cell may be in several groups. Group i's members
  are its cells in order.
- Adjacency: group i has T wires to group j (i != j) when some cell a in i
  and not in j has a grid neighbour b in j and not in i; the wires'
  direction is the first such (a ascending, then N, S, W, E). Wire
  (i, j, t) has the global index w = T * (pairs (i', j') < (i, j)) + t,
  pairs ordered by i then j. W_in(j): the wires (i, j, t) in w order.
- Every cell has four locals; local (x, k) is cell x's local k.
- Sink list L(c): for each group i holding c, ascending: its members'
  locals (member order, k = 0..3), then W_in(i); an entry already listed
  is skipped. A sink selector: 0 zero, 1 one, 2 + n entry n of L(c),
  anything else zero. Its width SB(c) is 5 bits if 2 + |L(c)| <= 32, else
  6; sink k of cell c sits at the cell's sink field + SB(c) k.
- Wire (i, j, t) list S: group i's members' locals (member order, k), then
  the wires (h, i, t) of W_in(i) with h != j whose turn is legal: straight
  (same direction), never a U-turn, and a turn onto a vertical output only
  for t < SPLIT, onto a horizontal one only for t >= SPLIT. A wire
  selector: 0 zero, 1 + n entry n of S. 5 bits each, wire w at vector bit
  N * cell_bits + wnet_bits + 5 w (after the word network).
- Edge io units (layout['edge'], RTL src/edge_io.v): cells N + u, outside
  every group. Every grid cell's list ends with their locals (unit order,
  k = 0..3). A unit's list is every grid local (cell order, k): 6-bit
  selectors. Unit u's field sits at edge_lsb + 80 u (edge_lsb: after the
  wire selectors): its io tile field [0, 52), then its four sinks, 6 bits
  each, from bit 52.
"""
from hardware.architecture import Grid, DIRS

DELTA = {'north': (-1, 0), 'south': (1, 0), 'west': (0, -1), 'east': (0, 1)}
OPP = {'north': 'south', 'south': 'north', 'west': 'east', 'east': 'west'}
LOCALS = 4


def overlap_groups(contract):
    g = contract['layout'].get('group') or {}
    return g.get('overlap') and [sorted(x) for x in g['cells']]


class OverlapGeometry(Grid):
    def __init__(self, contract):
        super().__init__(contract)
        g = contract['layout']['group']
        self.T, self.split, self.tracks = g['T'], g['split'], g['T']
        self.groups = [tuple(sorted(x)) for x in g['cells']]
        assert all(len(x) <= 4 for x in self.groups), 'a group holds at most four cells'
        assert sorted({c for x in self.groups for c in x}) == list(range(self.n)), 'groups must cover every cell'
        self.of = {c: [i for i, x in enumerate(self.groups) if c in x] for c in range(self.n)}
        adj = {}
        for i, A in enumerate(self.groups):
            for j, B in enumerate(self.groups):
                if i == j:
                    continue
                for a in A:
                    if a in B:
                        continue
                    for d in DIRS:
                        b = self.neighbour(a, d)
                        if b is not None and b in B and b not in A:
                            adj.setdefault((i, j), d)
        self.adj = dict(sorted(adj.items()))
        self.widx = {}
        for p, (i, j) in enumerate(self.adj):
            for t in range(self.T):
                self.widx[(i, j, t)] = self.T * p + t
        self.nwires = len(self.widx)
        self.win = {i: [w for w in sorted(self.widx, key=self.widx.get) if w[1] == i] for i in range(len(self.groups))}
        self.locs = {i: [('local', c, k) for c in x for k in range(LOCALS)] for i, x in enumerate(self.groups)}
        self.slist = {}
        for c in range(self.n):
            ins = []
            for i in self.of[c]:
                ins += [e for e in self.locs[i] + [('wire',) + w for w in self.win[i]] if e not in ins]
            # Edge io units' events follow, each unit whole and only where it
            # keeps the cell's selector width (RTL mesh.v sink_items): a
            # 5-bit list stays within 30 entries, any list within the RTL's
            # source width (layout edge 'entries').
            cap = self.c['layout'].get('edge', {}).get('entries', 10 ** 6)
            narrow = 2 + len(ins) <= 32
            for e in self.edge:
                if len(ins) + LOCALS <= (min(cap, 30) if narrow else cap):
                    ins = ins + [('local', e, k) for k in range(LOCALS)]
            self.slist[c] = ins
        for e in self.edge:
            self.slist[e] = [('local', c, k) for c in range(self.n) for k in range(LOCALS)]
        self.wlist = {}
        for (i, j, t) in self.widx:
            dout = self.adj[(i, j)]
            self.wlist[(i, j, t)] = list(self.locs[i]) + [('wire',) + w for w in self.win[i]
                                                          if w[2] == t and w[0] != j and self.passes(self.adj[(w[0], i)], dout, t)]

    def passes(self, din, dout, t):
        if din == dout:
            return True
        if din == OPP[dout]:
            return False
        return (t < self.split) == (dout in ('north', 'south'))

    def sink_bits(self, c):
        if c in self.edge:
            return self.c['layout']['edge']['sink_bits']
        return max(5, (1 + len(self.slist[c])).bit_length())   # 2 constants + the list

    def edge_lsb(self, c):
        lay = self.c['layout']
        return self.wire_lsb(self.nwires) + lay['edge']['bits'] * (c - self.n)

    def sink_lsb(self, c, k):
        lay = self.c['layout']
        if c in self.edge:
            return self.edge_lsb(c) + lay['edge']['sink_lsb'] + self.sink_bits(c) * k
        return c * lay['cell_bits'] + lay['sink_lsb'] + self.sink_bits(c) * k

    def wire_lsb(self, w):
        lay = self.c['layout']
        return self.n * lay['cell_bits'] + lay['wnet_bits'] + 5 * w


class OverlapRRG(OverlapGeometry):
    """Routing graph with fabric_arch.RRG's interface. Nodes: ('opin', cell,
    k), ('ipin', cell, k), ('arrive', cell), ('track', i, j, t) = wire i -> j
    on track t."""

    def __init__(self, contract):
        super().__init__(contract)
        for c in range(self.n):
            assert self.nlocals(c) <= LOCALS
        self.out, self.into = {}, {}

        def node(n):
            self.out.setdefault(n, []); self.into.setdefault(n, [])

        def edge(a, b, v):
            node(a); node(b)
            self.out[a].append((b, v)); self.into[b].append((a, v))

        def as_node(e):
            return ('opin', e[1], e[2]) if e[0] == 'local' else ('track',) + e[1:]

        for c in range(self.ncells):
            for k in range(self.nlocals(c)):
                node(('opin', c, k))
            for k in range(self.nsinks(c)):
                node(('ipin', c, k))
            node(('arrive', c))
        for w in self.widx:
            node(('track',) + w)
        real = lambda e: e[0] == 'wire' or e[2] < self.nlocals(e[1])
        for c in range(self.ncells):
            for n, e in enumerate(self.slist[c]):
                if not real(e):
                    continue
                for k in range(self.nsinks(c)):
                    edge(as_node(e), ('ipin', c, k), 2 + n)
                edge(as_node(e), ('arrive', c), None)
        for w, srcs in self.wlist.items():
            for n, e in enumerate(srcs):
                if real(e):
                    edge(as_node(e), ('track',) + w, 1 + n)
        ng = len(self.groups)
        d = [[0 if a == b else 99 for b in range(ng)] for a in range(ng)]
        for (i, j) in self.adj:
            d[i][j] = 1
        for k in range(ng):
            for a in range(ng):
                for b in range(ng):
                    d[a][b] = min(d[a][b], d[a][k] + d[k][b])
        self.cdist = d

    def manhattan(self, a, b):
        if a is None or b is None:
            return 0
        if a in self.edge or b in self.edge:
            return 1                     # one selector, from or to any grid cell
        return min(self.cdist[i][j] for i in self.of[a] for j in self.of[b])

    def cell_of(self, node):
        if node[0] == 'track':
            return self.groups[node[2]][0]
        return node[1] if node[0] in ('opin', 'ipin', 'arrive') else None

    def owner(self, node):
        return node[1] if node[0] == 'ipin' else None

    def value(self, a, b):
        for n, v in self.out[a]:
            if n == b:
                return v
        raise KeyError((a, b))

    def pack_field(self, key, v):
        lay = self.c['layout']
        owner, what, ctx = key[:3]
        if ctx:
            return None
        if what == 'track':
            return self.wire_lsb(self.widx[(owner, key[3], key[4])]), v
        if what == 'sink':
            return self.sink_lsb(owner, key[3]), v
        raise ValueError(key)


class OverlapSim(OverlapGeometry):
    """Decode a vector as src/mesh.v GROUP=2 does (from the encoding text)."""

    def __init__(self, contract, bits):
        super().__init__(contract)
        self.bits, self.lay = bits, contract['layout']

    def field(self, lsb, width):
        return (self.bits >> lsb) & ((1 << width) - 1)

    def contexts(self, cell):
        return 1

    def trans(self, cell, ctx):
        return (0, 0, 0, 0)

    def local(self, cell, k):
        return ('opin', cell, k) if k < self.nlocals(cell) else ('const', 0)

    def entry(self, e, depth):
        return self.local(e[1], e[2]) if e[0] == 'local' else self.wire(e[1:], depth + 1)

    def wire(self, w, depth=0):
        if depth > 4 * self.n:
            raise RuntimeError('combinational loop')
        v = self.field(self.wire_lsb(self.widx[w]), 5)
        srcs = self.wlist[w]
        return ('const', 0) if v == 0 or v > len(srcs) else self.entry(srcs[v - 1], depth)

    def select(self, cell, v, ctx=None):
        if v < 2:
            return ('const', v)
        ins = self.slist[cell]
        return self.entry(ins[v - 2], 0) if v - 2 < len(ins) else ('const', 0)

    def sink(self, cell, k, ctx=None):
        sb = self.sink_bits(cell)
        v = self.field(self.sink_lsb(cell, k), sb)
        return self.select(cell, v)
