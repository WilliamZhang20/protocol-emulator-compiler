"""Group-switch routing graphs from an explicit list of groups (study,
2026-11-30). Generalises switch_study/cluster_rrg.ClusterRRG (rectangular
2 x 2 blocks) to any grouping, including overlapping groups such as the
corner switches {0, 1, 5, 6} and {5, 6, 10, 11}.

GroupsRRG(contract, groups, T, split=1, wires=None):
  groups  list of cell lists; a cell may be in several groups.
  Each group has one switch:
    - every sink of every member selects any local output of any member of
      ANY group the cell belongs to, or any wire entering any of them
      (so a cell in two groups reaches both switches);
    - each outgoing wire (ga -> gb, track t) selects any local of ga or a
      wire entering ga on the same track, not from gb, straight or turning
      by the mesh's rule (vertical out only for t < split).
  Adjacency: groups A and B get T wires each way when some cell a in A \\ B
  is a grid neighbour of some b in B \\ A (direction = a -> b). `wires`
  overrides it: {(ga, gb): direction}. A structural-loop check
  (`loop_free`) confirms no configuration can close a combinational loop
  through the wire selectors, as LibreLane's synthesis check requires.
Interface: the subset of fabric_arch.RRG that fabric_map.route uses.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
from hardware.architecture import Grid, DIRS

DELTA = {'north': (-1, 0), 'south': (1, 0), 'west': (0, -1), 'east': (0, 1)}


class GroupsRRG(Grid):
    def __init__(self, contract, groups, T, split=1, wires=None, name=''):
        super().__init__(contract)
        self.name, self.T, self.split, self.tracks = name, T, split, T
        self.groups = [tuple(sorted(g)) for g in groups]
        cover = sorted(c for g in self.groups for c in g)
        assert set(cover) == set(range(self.n)), f'{name}: groups must cover every cell'
        self.of = {c: [i for i, g in enumerate(self.groups) if c in g] for c in range(self.n)}
        if wires is None:
            wires = {}
            for i, A in enumerate(self.groups):
                for j, B in enumerate(self.groups):
                    if i == j:
                        continue
                    for a in set(A) - set(B):
                        for d in DIRS:
                            b = self.neighbour(a, d)
                            if b is not None and b in B and b not in A:
                                wires.setdefault((i, j), d)
        self.adj = dict(sorted(wires.items()))
        self.out, self.into, self.sel = {}, {}, {}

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
        self.win = {i: [] for i in range(len(self.groups))}
        for (i, j) in self.adj:
            for t in range(T):
                w = ('track', i, j, t)
                node(w); self.win[j].append(w)
        locs = {i: [('opin', c, k) for c in g for k in range(self.nlocals(c))] for i, g in enumerate(self.groups)}
        for c in range(self.n):
            ins = []
            for i in self.of[c]:
                ins += [x for x in locs[i] + self.win[i] if x not in ins]
            for k in range(self.nsinks(c)):
                for a in ins:
                    edge(a, ('ipin', c, k))
                self.sel[('ipin', c, k)] = 2 + len(ins)
            for a in ins:
                edge(a, ('arrive', c))
        for (i, j), dout in self.adj.items():
            for t in range(T):
                w = ('track', i, j, t)
                srcs = list(locs[i]) + [x for x in self.win[i] if x[3] == t and x[1] != j
                                        and self.passes(self.adj[(x[1], i)], dout, t)]
                for a in srcs:
                    edge(a, w)
                self.sel[w] = 1 + len(srcs)
        self.cdist = self._group_distances()

    def passes(self, din, dout, t):
        if din == dout:
            return True
        if DELTA[din][0] == -DELTA[dout][0] and DELTA[din][1] == -DELTA[dout][1]:
            return False                                  # U-turn
        return (t < self.split) == (dout in ('north', 'south'))

    def loop_free(self):
        """No cycle among wire selectors (any configuration)."""
        g = {n: [b for b, _ in self.out[n] if b[0] == 'track'] for n in self.out if n[0] == 'track'}
        state = {}

        def dfs(u):
            state[u] = 1
            for v in g[u]:
                if state.get(v) == 1 or (v not in state and not dfs(v)):
                    return False
            state[u] = 2
            return True
        return all(dfs(u) for u in g if u not in state)

    def _group_distances(self):
        ng = len(self.groups); INF = 99
        d = [[0 if a == b else INF for b in range(ng)] for a in range(ng)]
        for (i, j) in self.adj:
            d[i][j] = 1
        for k in range(ng):
            for a in range(ng):
                for b in range(ng):
                    d[a][b] = min(d[a][b], d[a][k] + d[k][b])
        return d

    def manhattan(self, a, b):
        if a is None or b is None:
            return 0
        return min(self.cdist[i][j] for i in self.of[a] for j in self.of[b])

    def cell_of(self, node):
        if node[0] == 'track':
            return self.groups[node[2]][0]
        return node[1] if node[0] in ('opin', 'ipin', 'arrive') else None

    def summary(self):
        sinks = sorted({w for n, w in self.sel.items() if n[0] == 'ipin'})
        wires = sorted({w for n, w in self.sel.items() if n[0] == 'track'})
        return dict(groups=[list(g) for g in self.groups], adjacency={f'{i}->{j}': d for (i, j), d in self.adj.items()},
                    wires=sum(1 for n in self.into if n[0] == 'track'), sink_widths=sinks, wire_widths=wires,
                    loop_free=self.loop_free())
