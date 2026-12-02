"""Group switches (switch_study/README.md): one switch per group of cells
instead of one per cell. The RTL is src/mesh.v GROUP=1 in the RTL
repository; this module is the compiler's routing graph (GroupRRG), its
encoding and an independent decoder (GroupSim) for fabric_map.check.

Encoding (the RTL implements the same text):
- Groups: by default cell (row, col) is in group (row // 2) * GC +
  (col // 2), GC = ceil(cols / 2) (2 x 2 blocks, ragged at the edge);
  layout['group']['cells'], when given, lists the groups' cells instead
  (RTL GMAP: each cell's group). A group's members are its cells in
  ascending order (m = 0..NM-1).
- Links: group g has a link to group h when a cell of g has a grid
  neighbour in h; its direction is the first (cell of g ascending, then
  N, S, W, E) that reaches h. A group's links are ordered by direction
  (N, S, W, E), then by h: with 2 x 2 blocks, the sides that have a
  neighbouring group. W_in: for each link, T wires from that neighbour
  (its outgoing wires toward this group), t = 0..T-1.
- Sink selector (each member's own sink field, 5 bits per sink, as today):
  0 zero, 1 one, 2 + 4m + k local k of member m, 2 + 4 NM + j wire
  W_in[j], anything else zero.
- Outgoing wire (link l of direction d, track t): 0 zero, 1 + 4m + k
  local k of member m, 1 + 4 NM + j the j-th wire of W_in that has track
  index t, comes over a link whose direction is not d (no U-turn) and
  either is the opposite of d (straight) or turns legally: onto a vertical
  output (d = N, S) only for t < SPLIT, onto a horizontal one only for
  t >= SPLIT (the mesh's turn rule: wires keep their index, so no loop
  can close).
- Storage: the group's outgoing-wire selectors in order (links, then t)
  q = 0, 1, ...: 5 bits each in member q // 9's context-0 track field,
  bits [5 (q % 9) +: 5].
"""
from hardware.architecture import Grid, DIRS

OPP = {'north': 'south', 'south': 'north', 'west': 'east', 'east': 'west'}
SLOTS_PER_CELL = 9


def group_cells(contract):
    """The groups' cells (each list ascending), group id = position."""
    g = contract['layout']['group']
    if g.get('cells'):
        return [sorted(x) for x in g['cells']]
    rows, cols = contract['rows'], contract['cols']
    gw, gh = g['w'], g['h']
    gcols = (cols + gw - 1) // gw
    out = [[] for _ in range(((rows + gh - 1) // gh) * gcols)]
    for c in range(rows * cols):
        out[(c // cols) // gh * gcols + (c % cols) // gw].append(c)
    return out


class GroupGeometry(Grid):
    def __init__(self, contract):
        super().__init__(contract)
        g = contract['layout']['group']
        self.T, self.split = g['T'], g['split']
        self.members = dict(enumerate(group_cells(contract)))
        self.group = {c: gi for gi, cs in self.members.items() for c in cs}
        assert sorted(self.group) == list(range(self.n)) and sum(map(len, self.members.values())) == self.n, \
            'groups must partition the cells'
        self.tracks = self.T
        # links[g]: [(label, direction, h)] in encoding order. The label is
        # the direction, or direction:h where g has two links that way.
        self.links = {}
        for gi, cs in self.members.items():
            found = {}
            for a in cs:
                for d in DIRS:
                    b = self.neighbour(a, d)
                    if b is not None and self.group[b] != gi:
                        found.setdefault(self.group[b], d)
            ls = sorted(((d, h) for h, d in found.items()), key=lambda x: (DIRS.index(x[0]), x[1]))
            dup = {d for d, _ in ls if sum(1 for e, _ in ls if e == d) > 1}
            self.links[gi] = [(f'{d}:{h}' if d in dup else d, d, h) for d, h in ls]
        self.lmap = {(gi, lab): (d, h) for gi, ls in self.links.items() for lab, d, h in ls}
        self.back = {(gi, lab): next(l2 for l2, _, h2 in self.links[h] if h2 == gi)
                     for gi, ls in self.links.items() for lab, d, h in ls}
        self.gdist = {}
        for s in self.members:
            dist, todo = {s: 0}, [s]
            for x in todo:
                for _, _, h in self.links[x]:
                    if h not in dist:
                        dist[h] = dist[x] + 1; todo.append(h)
            self.gdist[s] = dist

    def gneighbour(self, g, label):
        return self.lmap[(g, label)][1]

    def sides(self, g):
        """The group's link labels, in encoding order."""
        return [lab for lab, _, _ in self.links[g]]

    def win(self, g):
        """W_in: (link label it comes over, t) in encoding order."""
        return [(s, t) for s in self.sides(g) for t in range(self.T)]

    def legal(self, g, d, t, s, tt):
        """May outgoing link d (a label), track t, take the wire arriving
        over link s, track tt?"""
        dd, sd = self.lmap[(g, d)][0], self.lmap[(g, s)][0]
        return tt == t and sd != dd and (sd == OPP[dd] or (t < self.split) == (dd in ('north', 'south')))

    def allowed(self, g, d, t):
        """The incoming wires an outgoing (d, t) may take, in W_in order."""
        return [(s, tt) for s, tt in self.win(g) if self.legal(g, d, t, s, tt)]

    def wire_slot(self, g, d, t):
        """(member cell, bit offset in its track field) of outgoing (d, t)."""
        q = [(s, tt) for s in self.sides(g) for tt in range(self.T)].index((d, t))
        return self.members[g][q // SLOTS_PER_CELL], 5 * (q % SLOTS_PER_CELL)


class GroupRRG(GroupGeometry):
    """Routing graph with fabric_arch.RRG's interface. Nodes: ('opin', cell,
    k), ('ipin', cell, k), ('arrive', cell), ('track', g, d, t) = the wire
    leaving group g toward side d on track t."""

    def __init__(self, contract):
        super().__init__(contract)
        self.out, self.into = {}, {}

        def node(n):
            self.out.setdefault(n, []); self.into.setdefault(n, [])

        def edge(a, b, v):
            node(a); node(b)
            self.out[a].append((b, v)); self.into[b].append((a, v))

        for c in range(self.n):
            for k in range(self.nlocals(c)):
                node(('opin', c, k))
            for k in range(self.nsinks(c)):
                node(('ipin', c, k))
            node(('arrive', c))
        for g, ms in self.members.items():
            nm = len(ms)
            locs = [(('opin', c, k), 4 * m + k) for m, c in enumerate(ms) for k in range(self.nlocals(c))]
            win = [(('track', self.gneighbour(g, s), self.back[(g, s)], t), j) for j, (s, t) in enumerate(self.win(g))]
            for c in ms:
                for k in range(self.nsinks(c)):
                    for a, i in locs:
                        edge(a, ('ipin', c, k), 2 + i)
                    for a, j in win:
                        edge(a, ('ipin', c, k), 2 + 4 * nm + j)
                for a, _ in locs + win:
                    edge(a, ('arrive', c), None)
            for d in self.sides(g):
                for t in range(self.T):
                    w = ('track', g, d, t)
                    node(w)
                    for a, i in locs:
                        edge(a, w, 1 + i)
                    for j, (s, tt) in enumerate(self.allowed(g, d, t)):
                        edge(('track', self.gneighbour(g, s), self.back[(g, s)], tt), w, 1 + 4 * nm + j)

    def manhattan(self, a, b):
        if a is None or b is None:
            return 0
        return self.gdist[self.group[a]][self.group[b]]

    def cell_of(self, node):
        if node[0] == 'track':
            return self.members[self.gneighbour(node[1], node[2])][0]
        return node[1] if node[0] in ('opin', 'ipin', 'arrive') else None

    def owner(self, node):
        return node[1] if node[0] == 'ipin' else None

    def value(self, a, b):
        for n, v in self.out[a]:
            if n == b:
                return v
        raise KeyError((a, b))

    def pack_field(self, key, v):
        """(bit offset in the whole vector, value) of an emitted field, or
        None for a field this layout does not hold (contexts 1-3)."""
        lay = self.c['layout']
        owner, what, ctx = key[:3]
        if ctx:
            return None
        if what == 'track':
            g, d, t = owner, key[3], key[4]
            cell, off = self.wire_slot(g, d, t)
            return cell * lay['cell_bits'] + lay['track_lsb'] + off, v
        if what == 'sink':
            return owner * lay['cell_bits'] + lay['sink_lsb'] + 5 * key[3], v
        raise ValueError(key)


class GroupSim(GroupGeometry):
    """Decode a vector as src/mesh.v GROUP=1 does (from the encoding text,
    not from GroupRRG's tables)."""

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

    def _win(self, g, j, depth):
        s, t = self.win(g)[j]
        return self.wire(self.gneighbour(g, s), self.back[(g, s)], t, depth + 1)

    def wire(self, g, d, t, depth=0):
        if depth > 4 * self.n:
            raise RuntimeError('combinational loop')
        q = [(s, tt) for s in self.sides(g) for tt in range(self.T)].index((d, t))
        cell = self.members[g][q // SLOTS_PER_CELL]
        v = self.field(cell * self.lay['cell_bits'] + self.lay['track_lsb'] + 5 * (q % SLOTS_PER_CELL), 5)
        nm = len(self.members[g])
        if v == 0:
            return ('const', 0)
        if v < 1 + 4 * nm:
            m, k = divmod(v - 1, 4)
            return self.local(self.members[g][m], k)
        j = v - 1 - 4 * nm
        # The j-th legal incoming wire for (d, t), recomputed from the rule.
        legal = [jj for jj, (s, tt) in enumerate(self.win(g)) if self.legal(g, d, t, s, tt)]
        return self._win(g, legal[j], depth) if j < len(legal) else ('const', 0)

    def select(self, cell, v, ctx=None):
        g = self.group[cell]
        nm = len(self.members[g])
        if v == 0:
            return ('const', 0)
        if v == 1:
            return ('const', 1)
        if v < 2 + 4 * nm:
            m, k = divmod(v - 2, 4)
            return self.local(self.members[g][m], k)
        j = v - 2 - 4 * nm
        return self._win(g, j, 0) if j < len(self.win(g)) else ('const', 0)

    def sink(self, cell, k, ctx=None):
        v = self.field(cell * self.lay['cell_bits'] + self.lay['sink_lsb'] + 5 * k, 5)
        return self.select(cell, v)
