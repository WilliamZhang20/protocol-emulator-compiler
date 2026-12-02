"""Candidate routing graphs for the shared-switch study, with the same node
interface as fabric_arch.RRG (what fabric_map.route needs: out, into,
tracks, manhattan, cell_of, neighbour).

ClusterRRG(contract, gw, gh, T, sink_ext=True, direct=None):
  PEs keep their positions and kinds (placement is unchanged: any PE is
  assigned on its own). Cells are grouped into gw x gh blocks (ragged at
  the edge); each group has ONE switch:
    - every sink of every PE in the group may select any local output of
      any PE in the group (intra-group: 0 wire hops), and, if sink_ext,
      any wire entering the group;
    - for each neighbouring group (a shared side), T wires each way; each
      outgoing wire selects any local output in the group or any wire
      entering from another neighbour (pass-through; no U-turn).
  Wire nodes: ('track', g_from, g_to, t). Many simultaneous connections:
  every selector is independent (a crossbar, not a bus).
  direct: optional extra PE->PE links: list of (cell_a, cell_b) pairs that
  get one dedicated wire each way into the other's sinks (a 'direct link').
"""
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend'))
from hardware.architecture import Grid, DIRS


class ClusterRRG(Grid):
    def __init__(self, contract, gw, gh, T, sink_ext=True, direct=(), split=None):
        super().__init__(contract)
        self.gw, self.gh, self.T = gw, gh, T
        self.tracks = T
        self.group = {c: (r // gh, k // gw) for c in range(self.n) for r, k in [self.pos(c)]}
        self.members = {}
        for c, g in self.group.items():
            self.members.setdefault(g, []).append(c)
        gs = sorted(self.members)
        adj = set()
        for c in range(self.n):
            for d in DIRS:
                nb = self.neighbour(c, d)
                if nb is not None and self.group[nb] != self.group[c]:
                    adj.add((self.group[c], self.group[nb]))
        self.adj = sorted(adj)
        self.out, self.into = {}, {}
        self.sel = {}     # selector node -> number of inputs (for area)

        def node(n):
            self.out.setdefault(n, []); self.into.setdefault(n, [])

        def edge(a, b):
            node(a); node(b)
            self.out[a].append((b, None)); self.into[b].append((a, None))

        for c in range(self.n):
            for k in range(self.nlocals(c)):
                node(('opin', c, k))
            for k in range(self.nsinks(c)):
                node(('ipin', c, k))
            node(('arrive', c))
        wires_in = {g: [] for g in gs}
        for (ga, gb) in self.adj:
            for t in range(T):
                w = ('track', ga, gb, t)
                node(w)
                wires_in[gb].append(w)
        for g in gs:
            locs = [('opin', c, k) for c in self.members[g] for k in range(self.nlocals(c))]
            for c in self.members[g]:
                ins = locs + (wires_in[g] if sink_ext else [])
                for k in range(self.nsinks(c)):
                    for a in ins:
                        edge(a, ('ipin', c, k))
                    self.sel[('ipin', c, k)] = 2 + len(ins)
                for a in locs + wires_in[g]:
                    edge(a, ('arrive', c))
            for (ga, gb) in self.adj:
                if ga != g:
                    continue
                for t in range(T):
                    w = ('track', ga, gb, t)
                    if split is None:
                        srcs = locs + [x for x in wires_in[g] if x[1] != gb]
                    else:
                        # The mesh's turn rule, per group wire: a wire keeps
                        # its index; straight through always, a turn only
                        # onto a vertical output for t < split, only onto a
                        # horizontal one otherwise. No loop can close.
                        srcs = locs + [x for x in wires_in[g] if x[3] == t and x[1] != gb and self.passes(x[1], ga, gb, t, split)]
                    for a in srcs:
                        edge(a, w)
                    self.sel[w] = 1 + len(srcs)
        for (a, b) in direct:
            for x, y in ((a, b), (b, a)):
                w = ('direct', x, y)
                for k in range(self.nlocals(x)):
                    edge(('opin', x, k), w)
                for k in range(self.nsinks(y)):
                    edge(w, ('ipin', y, k))
                    self.sel[('ipin', y, k)] = self.sel.get(('ipin', y, k), 0) + 1
                self.sel[w] = 1 + self.nlocals(x)

    @staticmethod
    def passes(gx, ga, gb, t, split):
        din = (ga[0] - gx[0], ga[1] - gx[1])      # travel direction into ga
        dout = (gb[0] - ga[0], gb[1] - ga[1])     # travel direction out of ga
        if din == dout:
            return True                           # straight
        vertical_out = dout[0] != 0
        return (t < split) == vertical_out

    def gcenter(self, g):
        cs = self.members[g]
        return sum(self.pos(c)[0] for c in cs) / len(cs), sum(self.pos(c)[1] for c in cs) / len(cs)

    def manhattan(self, a, b):
        # In group steps (one wire hop crosses one group boundary).
        if a is None or b is None:
            return 0
        (ra, ca), (rb, cb) = self.group[a], self.group[b]
        return abs(ra - rb) + abs(ca - cb)

    def cell_of(self, node):
        if node[0] == 'track':
            return self.members[node[2]][0]
        if node[0] == 'direct':
            return node[2]
        return node[1] if node[0] in ('opin', 'ipin', 'arrive') else None


def mesh_selectors(rrg):
    """Baseline mesh selector widths: track outputs 8:1, sinks 22:1."""
    sel = {}
    for n, ins in rrg.into.items():
        if n[0] == 'track':
            sel[n] = 8
        elif n[0] == 'ipin':
            sel[n] = 22
    return sel
