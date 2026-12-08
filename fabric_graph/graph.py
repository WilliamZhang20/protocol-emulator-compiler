"""A directed routing-resource graph with configuration fields: the single
description of a fabric's interconnect (after Canal, Melchert et al., IEEE
CAL 2023: nodes are things that can be driven, edges are wires, a node
with several incoming edges is a multiplexer).

Every edge into a multiplexed node carries the configuration that selects
it: the node's selector field (bit offset and width in the chip's
configuration image) and the code. An edge may also carry a delay (ns,
slow corner), filled from static timing of a real layout (delays.json).

Node names are tuples, first item the kind:
  ('local', cell, k)        PE output k (registered)
  ('edge', unit, k)         edge io event k
  ('const', v)              constant 0 or 1
  ('track', g, slot)        switch g's track slot (E/W/N/S)
  ('cb', g, slot)           switch g's connection-block output
  ('sink', cell, s)         PE input s (a sink multiplexer)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Field:
    lo: int        # bit offset in the configuration image
    width: int


@dataclass
class Edge:
    src: tuple
    dst: tuple
    code: int                  # selector value of dst that picks src
    delay: float | None = None


@dataclass
class Graph:
    name: str
    image_bits: int
    nodes: dict = field(default_factory=dict)     # name -> Field or None (not multiplexed)
    preds: dict = field(default_factory=dict)     # dst -> [Edge]
    succs: dict = field(default_factory=dict)     # src -> [Edge]

    def add_node(self, n, sel: Field | None = None):
        assert n not in self.nodes, n
        self.nodes[n] = sel
        self.preds.setdefault(n, [])
        self.succs.setdefault(n, [])

    def add_edge(self, src, dst, code):
        assert src in self.nodes and dst in self.nodes, (src, dst)
        assert self.nodes[dst] is not None, f'{dst} is not multiplexed'
        assert code < 1 << self.nodes[dst].width, (dst, code)
        assert all(e.code != code for e in self.preds[dst]), (dst, code)
        e = Edge(src, dst, code)
        self.preds[dst].append(e)
        self.succs[src].append(e)
        return e

    def edges(self):
        return [e for lst in self.preds.values() for e in lst]

    def edge(self, src, dst):
        for e in self.preds[dst]:
            if e.src == src:
                return e
        raise KeyError((src, dst))

    # -- configuration image ------------------------------------------------
    def encode(self, edges, image: int = 0) -> int:
        """Set each edge's selector in image (an int, bit i = image bit i).
        Two edges may not drive one multiplexer with different codes."""
        chosen = {}
        for e in edges:
            assert chosen.setdefault(e.dst, e.code) == e.code, f'{e.dst} driven twice'
            f = self.nodes[e.dst]
            image = image & ~(((1 << f.width) - 1) << f.lo) | (e.code << f.lo)
        return image

    def selected(self, image: int, n):
        """The edge image selects into multiplexer n, or None."""
        f = self.nodes[n]
        v = image >> f.lo & ((1 << f.width) - 1)
        for e in self.preds[n]:
            if e.code == v:
                return e
        return None

    def resolve(self, image: int, n):
        """The source node (local, edge or const) n carries under image."""
        seen = set()
        while self.nodes[n] is not None:
            assert n not in seen, f'loop at {n}'
            seen.add(n)
            e = self.selected(image, n)
            if e is None:
                return ('const', 0)
            n = e.src
        return n

    def is_acyclic(self) -> bool:
        indeg = {n: len(self.preds[n]) for n in self.nodes}
        todo = [n for n, d in indeg.items() if d == 0]
        done = 0
        while todo:
            n = todo.pop()
            done += 1
            for e in self.succs[n]:
                indeg[e.dst] -= 1
                if indeg[e.dst] == 0:
                    todo.append(e.dst)
        return done == len(self.nodes)

    # -- delays ---------------------------------------------------------------
    def load_delays(self, path: Path):
        """delays.json: {"<src>|<dst>": ns}, keys as written by key()."""
        table = json.loads(Path(path).read_text())
        for e in self.edges():
            e.delay = table.get(key(e))
        return sum(e.delay is not None for e in self.edges())


def key(e: Edge) -> str:
    return f'{"/".join(map(str, e.src))}|{"/".join(map(str, e.dst))}'
