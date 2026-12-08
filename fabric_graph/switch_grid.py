"""The 3 x 5 mesh's switch-grid interconnect (RTL repo src/mesh.v,
`SWITCH_GRID`, contract mesh_3x5_edgeio_d_sw), as a Graph.

8 switches at the interior grid intersections (switch g = 2 x 2 window g:
row g // 4, column g % 4), cells of window g = win_cell(g, m). Each switch
has 16 slots of a 5-bit selector at image bit TOP + 528 + 80 g + 5 s:
  s 0-2   E tracks (columns 0-2)   to switch g + 1
  s 3-5   W tracks (columns 1-3)   to switch g - 1
  s 6-7   N tracks (row 1)         to switch g - 4
  s 8-9   S tracks (row 0)         to switch g + 4
  s 10-15 connection-block outputs, read by the switch's corner cells
Selector codes: 0 none; 1-16 local 4m + k of window cell m; 17-19 the E
track i arriving from the west; 20-22 the W track arriving from the east;
23-24 the vertical track arriving (connection block only). E/W tracks
take only straight arrivals, N/S tracks take E/W turns (X then Y), and
nothing reads a connection-block output but a sink, so the graph is
acyclic. Sink s of cell c: selector of sw_bits(c) bits at 512 c + 192 +
sw_bits(c) s; 0 / 1 constants, then entry v - 2 of the cell's list: the
connection-block outputs of each switch at its corners (g ascending),
then the four events of each edge io unit.
"""
from __future__ import annotations

from .graph import Field, Graph

ROWS, COLS, CELLS, SWITCHES, EDGE_UNITS = 3, 5, 15, 8, 3
TOP = 7680
IMAGE_BITS = TOP + 1168
KIND = {0: 'logic', 1: 'logic', 2: 'logic', 3: 'timer', 4: 'timer', 5: 'timer', 6: 'crc', 7: 'shifter',
        8: 'timer', 9: 'shifter', 10: 'shifter', 11: 'timer', 12: 'timer', 13: 'shifter', 14: 'timer'}
NSINK = {'logic': 8, 'timer': 3, 'shifter': 6, 'crc': 6}
LOCALS = 4
SLOT_DIR = ['E'] * 3 + ['W'] * 3 + ['N'] * 2 + ['S'] * 2 + ['CB'] * 6


def win_cell(g: int, m: int) -> int:
    return 5 * (g // 4) + (g % 4) + (m % 2) + 5 * (m // 2)


def slot_exists(g: int, s: int) -> bool:
    if s >= 16:
        return False
    if s >= 10:
        return True
    if s < 3:
        return g % 4 < 3
    if s < 6:
        return g % 4 > 0
    if s < 8:
        return g // 4 == 1
    return g // 4 == 0


def cell_has(c: int, g: int) -> bool:
    return any(win_cell(g, m) == c for m in range(4))


def sink_list(c: int) -> list:
    out = [('cb', g, s) for g in range(SWITCHES) for s in range(10, 16) if cell_has(c, g)]
    return out + [('edge', u, k) for u in range(EDGE_UNITS) for k in range(4)]


def sink_bits(c: int) -> int:
    return 6 if 2 + len(sink_list(c)) > 32 else 5


def slot_node(g: int, s: int) -> tuple:
    return ('cb' if s >= 10 else 'track', g, s)


def slot_field(g: int, s: int) -> Field:
    return Field(TOP + 528 + 80 * g + 5 * s, 5)


def span(col: int, length: int, step: int) -> int:
    """Column a track driven at col reaches, `length` switches over in
    direction step, truncated at the grid edge (FPGA segments are too)."""
    return min(max(col + step * length, 0), 3)


def span(col: int, length: int, step: int) -> int:
    """Column a track driven at col reaches, `length` switches over in
    direction step, truncated at the grid edge (FPGA segments are too)."""
    return min(max(col + step * length, 0), 3)


def arrival_codes(g: int, lengths=(1, 1, 1)) -> dict:
    """code -> ('E'|'W'|'V', track arriving at switch g). Codes come in
    fixed blocks, as in mesh.v (17-19 E, 20-22 W, 23-24 vertical for the
    chip's (1, 1, 1)): E tracks from distance d, slot i at 17 + 3 (d - 1)
    + i; then the W block; then the two vertical tracks. lengths[i] is the
    span (switches) of horizontal slot i (E slot i, W slot 3 + i)."""
    row, col = divmod(g, 4)
    far = max(lengths)
    out = {}
    for c in range(4):
        h = 4 * row + c
        for i, ln in enumerate(lengths):
            if c < 3 and c < col and span(c, ln, +1) == col:
                out[17 + 3 * (col - c - 1) + i] = ('E', ('track', h, i))
            if c > 0 and c > col and span(c, ln, -1) == col:
                out[17 + 3 * far + 3 * (c - col - 1) + i] = ('W', ('track', h, 3 + i))
    for i in range(2):
        out[17 + 6 * far + i] = ('V', ('track', g + 4, 6 + i) if row == 0 else ('track', g - 4, 8 + i))
    return out


def arrivals(g: int, s: int, lengths=(1, 1, 1)) -> dict:
    """code -> the track arriving at switch g that slot s may select:
    E slots take E arrivals, W slots W arrivals, N/S slots both (X then Y
    turns), connection blocks everything."""
    out = {}
    for code, (d, n) in arrival_codes(g, lengths).items():
        if (d == 'E' and (s < 3 or s >= 6)) or (d == 'W' and (3 <= s < 6 or s >= 6)) or (d == 'V' and s >= 10):
            out[code] = n
    return out


SINK_BLOCK = {'logic': 'logic_', 'timer': 'timer', 'shifter': 'shifter', 'crc': 'crc'}
# Sinks each tile reads (src/tile_*.v sink_mux USED): the rest are configurable
# but read by nothing, so they have no cell in the layout.
SINK_USED = {'logic': 8, 'timer': 3, 'shifter': 6, 'crc': 5}


def anchor(n) -> str | None:
    """The kept cell of graph node n in the chip's flattened netlist
    (src/fabric_tap.v, src/switch_track_buf.v), or None."""
    kind = n[0]
    if kind == 'local':
        return f'fabric.fabric.local_tap_[{4 * n[1] + n[2]}].tap.fabric_tap_cell'
    if kind == 'edge':
        return f'fabric.fabric.local_tap_[{4 * (CELLS + n[1]) + n[2]}].tap.fabric_tap_cell'
    if kind == 'track':
        return f'fabric.fabric.switch_[{n[1]}].slot[{n[2]}].on.track.tb.switch_track_cell'
    if kind == 'cb':
        return f'fabric.fabric.switch_[{n[1]}].slot[{n[2]}].on.cb.tap.fabric_tap_cell'
    if kind == 'sink':
        k = KIND[n[1]]
        if n[2] >= SINK_USED[k]:
            return None
        return f'fabric.fabric.cells[{n[1]}].{SINK_BLOCK[k]}.tile.sinks.sink[{n[2]}].used.tap.fabric_tap_cell'
    return None


def build(lengths=(1, 1, 1)) -> Graph:
    """lengths: the span (switches) of horizontal track slot i; the chip is
    (1, 1, 1). Other mixes are study variants: their selector codes are
    the arrival order and their fields may need 6 bits (no image layout)."""
    gr = Graph('mesh_3x5_edgeio_d_sw' if tuple(lengths) == (1, 1, 1) else f'switch_grid_L{"".join(map(str, lengths))}',
               IMAGE_BITS)
    gr.add_node(('const', 0))
    gr.add_node(('const', 1))
    for c in range(CELLS):
        for k in range(LOCALS):
            gr.add_node(('local', c, k))
    for u in range(EDGE_UNITS):
        for k in range(4):
            gr.add_node(('edge', u, k))
    for g in range(SWITCHES):
        for s in range(16):
            if slot_exists(g, s):
                f = slot_field(g, s)
                top = max(arrival_codes(g, lengths))
                gr.add_node(slot_node(g, s), f if top < 32 else Field(f.lo, 6))
    for g in range(SWITCHES):
        for s in range(16):
            if not slot_exists(g, s):
                continue
            n = slot_node(g, s)
            for m in range(4):
                for k in range(LOCALS):
                    gr.add_edge(('local', win_cell(g, m), k), n, 1 + 4 * m + k)
            for code, src in arrivals(g, s, lengths).items():
                gr.add_edge(src, n, code)
    for c in range(CELLS):
        nb = sink_bits(c)
        for s in range(NSINK[KIND[c]]):
            n = ('sink', c, s)
            gr.add_node(n, Field(512 * c + 192 + nb * s, nb))
            gr.add_edge(('const', 0), n, 0)
            gr.add_edge(('const', 1), n, 1)
            for i, src in enumerate(sink_list(c)):
                gr.add_edge(src, n, 2 + i)
    return gr
