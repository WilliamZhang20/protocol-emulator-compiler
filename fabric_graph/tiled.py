"""Tiled switch grid (study): one switch per PE, at the PE's bottom-right
corner, as an FPGA tile pairs each logic block with one switch block and
its connection block. On the 3 x 5 mesh: switch (r, c) for every PE
(r, c), 15 switches; switch (r, c) touches PEs (r, c), (r, c+1), (r+1, c),
(r+1, c+1) where they exist.

Per switch: T_H tracks east and west on each horizontal link, T_V north
and south on each vertical link, P connection-block outputs. Track muxes
take the locals of the switch's PEs and straight arrivals; N/S tracks also
take E/W arrivals (X then Y), so the graph is acyclic. Connection blocks
take locals and every arrival. A sink reads the connection-block outputs
of the switches it may read (READS: 'own' = its own switch only, the FPGA
tile; 'corners' = every switch at its corners, as the 8-switch grid),
plus the edge io events, as today.

Node names follow switch_grid.py; switch index g = 5 r + c. No image
layout: fields are allocated in order (a study graph, not the chip).
"""
from __future__ import annotations

from .graph import Field, Graph
from .switch_grid import CELLS, EDGE_UNITS, KIND, LOCALS, NSINK

ROWS, COLS = 3, 5


def pes_of(g: int) -> list:
    r, c = divmod(g, COLS)
    return [5 * (r + dr) + c + dc for dr in (0, 1) for dc in (0, 1) if r + dr < ROWS and c + dc < COLS]


def switches_of(cell: int, reads: str) -> list:
    r, c = divmod(cell, COLS)
    if reads == 'own':
        return [cell]
    return [5 * (r - dr) + c - dc for dr in (0, 1) for dc in (0, 1) if r - dr >= 0 and c - dc >= 0]


def build(t_h=3, t_v=2, p=6, reads='corners') -> Graph:
    gr = Graph(f'tiled15_h{t_h}v{t_v}p{p}_{reads}', 0)
    bit = [0]

    def field(n_inputs):
        w = max(1, (n_inputs).bit_length())
        f = Field(bit[0], w)
        bit[0] += w
        return f

    gr.add_node(('const', 0))
    gr.add_node(('const', 1))
    for c in range(CELLS):
        for k in range(LOCALS):
            gr.add_node(('local', c, k))
    for u in range(EDGE_UNITS):
        for k in range(4):
            gr.add_node(('edge', u, k))
    # slots: E 0..t_h-1, W t_h..2t_h-1, N, S (t_v each), CB p
    E, W, N, S, CB = 0, t_h, 2 * t_h, 2 * t_h + t_v, 2 * t_h + 2 * t_v
    ns = CB + p

    def exists(g, s):
        r, c = divmod(g, COLS)
        if s < W:
            return c < COLS - 1
        if s < N:
            return c > 0
        if s < S:
            return r > 0
        if s < CB:
            return r < ROWS - 1
        return True

    def node(g, s):
        return ('cb' if s >= CB else 'track', g, s)

    def arrivals(g, s):
        r, c = divmod(g, COLS)
        e = [node(g - 1, E + i) for i in range(t_h)] if c > 0 else []
        w = [node(g + 1, W + i) for i in range(t_h)] if c < COLS - 1 else []
        n_ = [node(g + COLS, N + i) for i in range(t_v)] if r < ROWS - 1 else []   # N tracks from below
        s_ = [node(g - COLS, S + i) for i in range(t_v)] if r > 0 else []          # S tracks from above
        if s < W:
            return e
        if s < N:
            return w
        if s < S:
            return e + w + n_
        if s < CB:
            return e + w + s_
        return e + w + n_ + s_

    for g in range(ROWS * COLS):
        for s in range(ns):
            if exists(g, s):
                ins = 4 * len(pes_of(g)) + len(arrivals(g, s))
                gr.add_node(node(g, s), field(ins + 1))
    for g in range(ROWS * COLS):
        for s in range(ns):
            if not exists(g, s):
                continue
            code = 1
            for pe in pes_of(g):
                for k in range(LOCALS):
                    gr.add_edge(('local', pe, k), node(g, s), code)
                    code += 1
            for a in arrivals(g, s):
                if a in gr.nodes:
                    gr.add_edge(a, node(g, s), code)
                code += 1
    for c in range(CELLS):
        lst = [node(g, CB + i) for g in switches_of(c, reads) for i in range(p)]
        lst += [('edge', u, k) for u in range(EDGE_UNITS) for k in range(4)]
        for s in range(NSINK[KIND[c]]):
            n = ('sink', c, s)
            gr.add_node(n, field(len(lst) + 2))
            gr.add_edge(('const', 0), n, 0)
            gr.add_edge(('const', 1), n, 1)
            for i, src in enumerate(lst):
                gr.add_edge(src, n, 2 + i)
    gr.image_bits = bit[0]
    return gr
