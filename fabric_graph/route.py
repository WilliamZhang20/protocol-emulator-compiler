"""Negotiated-congestion routing (PathFinder) on a fabric Graph.

Every multiplexed interior node (track, connection-block output) carries
one net; a net is a source node (a PE or edge io local) and the sink nodes
that read it. Each net is routed as a tree: every sink by a cheapest path
from the tree built so far. Node cost is (base + history) * (1 + present
overuse penalty), the penalty growing each iteration (McMurchie and
Ebeling, FPGA 1995). base(n) is 1, or the node's incoming edge delay when
a delay table is given (a delay-driven router; the slack-driven version
is next).
"""
from __future__ import annotations

import collections
import heapq

from .graph import Graph


def nets_of(g: Graph, image: int) -> dict:
    """source -> set of sinks, for every sink the image connects to a
    PE or edge io local."""
    nets = collections.defaultdict(set)
    for n in g.nodes:
        if n[0] == 'sink':
            src = g.resolve(image, n)
            if src[0] in ('local', 'edge'):
                nets[src].add(n)
    return dict(nets)


def route(g: Graph, nets: dict, iters: int = 60, delay=None):
    """{net source: {node: parent}} (the tree), or None if no legal
    routing was found in iters iterations."""
    hist = collections.Counter()
    for it in range(iters):
        use = collections.Counter()
        trees = {}
        pres = 0.5 * 1.6 ** it
        for src, sinks in sorted(nets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            parent = {src: None}
            for t in sorted(sinks):
                if t in parent:
                    continue
                best = {n: 0.0 for n in parent}
                pq = [(0.0, n) for n in parent]
                heapq.heapify(pq)
                prev = {}
                found = False
                while pq:
                    c0, n = heapq.heappop(pq)
                    if c0 > best.get(n, 1e18):
                        continue
                    if n == t:
                        found = True
                        break
                    for e in g.succs[n]:
                        m = e.dst
                        if m[0] == 'sink' and m != t:
                            continue
                        base = 1.0 if delay is None else delay(e)
                        cost = base if m[0] == 'sink' else \
                            (base + hist[m]) * (1 + pres * max(0, use[m] + 1 - 1))
                        c1 = c0 + cost
                        if c1 < best.get(m, 1e18):
                            best[m] = c1
                            prev[m] = n
                            heapq.heappush(pq, (c1, m))
                if not found:
                    return None
                n = t
                while n not in parent:
                    parent[n] = prev[n]
                    if n[0] in ('track', 'cb'):
                        use[n] += 1
                    n = prev[n]
            trees[src] = parent
        over = [n for n, u in use.items() if u > 1]
        if not over:
            return trees
        for n in over:
            hist[n] += use[n] - 1
    return None


def paths(trees: dict):
    """(source, sink, [nodes from source to sink]) for every routed sink."""
    for src, parent in trees.items():
        for n in parent:
            if n[0] == 'sink':
                p = [n]
                while parent[p[-1]] is not None:
                    p.append(parent[p[-1]])
                yield src, n, p[::-1]
