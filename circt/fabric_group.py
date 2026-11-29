"""Group switches (switch_study/README.md): one switch per 2 x 2 block of
cells instead of one per cell. The RTL is src/mesh.v GROUP=1 in the RTL
repository; this module is the compiler's routing graph (GroupRRG), its
encoding and an independent decoder (GroupSim) for fabric_map.check.

Encoding (the RTL implements the same text):
- Groups: cell (row, col) is in group (row // 2, col // 2); a group's
  members are its cells in ascending order (m = 0..NM-1). Ragged at the
  edge of the grid.
- A group's sides, in the order N, S, W, E, that have a neighbouring
  group. W_in: for each such side, T wires from that neighbour (its
  outgoing wires toward this group), t = 0..T-1.
- Sink selector (each member's own sink field, 5 bits per sink, as today):
  0 zero, 1 one, 2 + 4m + k local k of member m, 2 + 4 NM + j wire
  W_in[j], anything else zero.
- Outgoing wire (side d, track t): 0 zero, 1 + 4m + k local k of member m,
  1 + 4 NM + j the j-th wire of W_in that has track index t, does not come
  from side d (no U-turn) and either comes from the side opposite d
  (straight) or turns legally: onto a vertical output (d = N, S) only
  for t < SPLIT, onto a horizontal one only for t >= SPLIT (the mesh's
  turn rule: wires keep their index, so no loop can close).
- Storage: the group's outgoing-wire selectors in order (sides N, S, W, E
  that exist, then t) q = 0, 1, ...: 5 bits each in member q // 9's
  context-0 track field, bits [5 (q % 9) +: 5].
"""
from fabric_arch import Grid, DIRS

SIDE_DELTA = {'north': (-1, 0), 'south': (1, 0), 'west': (0, -1), 'east': (0, 1)}
OPP = {'north': 'south', 'south': 'north', 'west': 'east', 'east': 'west'}
SLOTS_PER_CELL = 9


class GroupGeometry(Grid):
    def __init__(self, contract):
        super().__init__(contract)
        g = contract['layout']['group']
        self.gw, self.gh, self.T, self.split = g['w'], g['h'], g['T'], g['split']
        self.grows = (self.rows + self.gh - 1) // self.gh
        self.gcols = (self.cols + self.gw - 1) // self.gw
        self.members = {}
        for c in range(self.n):
            r, k = self.pos(c)
            self.members.setdefault((r // self.gh, k // self.gw), []).append(c)
        self.group = {c: g for g, cs in self.members.items() for c in cs}
        self.tracks = self.T

    def gneighbour(self, g, side):
        dr, dc = SIDE_DELTA[side]
        r, c = g[0] + dr, g[1] + dc
        return (r, c) if 0 <= r < self.grows and 0 <= c < self.gcols else None

    def sides(self, g):
        return [s for s in DIRS if self.gneighbour(g, s) is not None]

    def win(self, g):
        """W_in: (side it comes from, t) in encoding order."""
        return [(s, t) for s in self.sides(g) for t in range(self.T)]

    def allowed(self, g, d, t):
        """The incoming wires an outgoing (d, t) may take, in W_in order."""
        out = []
        for s, tt in self.win(g):
            if tt != t or s == d:
                continue
            straight = s == OPP[d]
            if straight or (t < self.split) == (d in ('north', 'south')):
                out.append((s, tt))
        return out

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
            win = [(('track', self.gneighbour(g, s), OPP[s], t), j) for j, (s, t) in enumerate(self.win(g))]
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
                        edge(('track', self.gneighbour(g, s), OPP[s], tt), w, 1 + 4 * nm + j)

    def manhattan(self, a, b):
        if a is None or b is None:
            return 0
        (ra, ca), (rb, cb) = self.group[a], self.group[b]
        return abs(ra - rb) + abs(ca - cb)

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
        return self.wire(self.gneighbour(g, s), OPP[s], t, depth + 1)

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
        legal = []
        for jj, (s, tt) in enumerate(self.win(g)):
            if tt == t and s != d and (s == OPP[d] or (t < self.split) == (d in ('north', 'south'))):
                legal.append(jj)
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
