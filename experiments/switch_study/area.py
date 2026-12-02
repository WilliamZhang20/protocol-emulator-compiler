import sys, math
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
import sys as _target_sys
import pathlib as _target_path
_target_sys.path.insert(0, str(_target_path.Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
from hardware.architecture import RRG
from cluster_rrg import ClusterRRG, mesh_selectors
CON = next(c for c in logic_meshes() if c['name'] == 'mesh_3x5_A3B')
cal = [tuple(map(float, l.split())) for l in open(str(__import__('pathlib').Path(__file__).resolve().parent / 'mux_cal.txt'))]
def sel_area(w):
    """logic + latches of one w:1 selector (interpolated on the calibration)."""
    if w <= 1: return 0.0
    bits = math.ceil(math.log2(w))
    pts = [(c[0], c[2]) for c in cal]
    for (w0, a0), (w1, a1) in zip(pts, pts[1:]):
        if w0 <= w <= w1:
            logic = a0 + (a1 - a0) * (w - w0) / (w1 - w0); break
    else:
        logic = pts[-1][1] * w / pts[-1][0] if w > pts[-1][0] else pts[0][1] * w / pts[0][0]
    return logic + bits * 27.216, bits
def report(name, sel, wires, wlen):
    a = sum(sel_area(w)[0] for w in sel.values()); b = sum(sel_area(w)[1] for w in sel.values())
    print(f'{name:12} selectors {len(sel):4}  cfg bits {b:5}  area {a/1000:6.1f}k um2  inter-switch wires {wires:4}  wire length {wlen:6.0f} pitches')
base = RRG(CON); s = mesh_selectors(base)
ntr = sum(1 for n in base.into if n[0] == 'track')
report('mesh_T4', s, ntr, ntr * 1.0)
import copy
for T, split in [(3, 2), (2, 1)]:
    c2 = copy.deepcopy(CON); c2['layout']['tracks'] = T; c2['encoding']['turn_split'] = split
    r = RRG(c2); sel = {n: (8 if n[0] == 'track' else 2 + 4 + 4 * T) for n in r.into if n[0] in ('track', 'ipin')}
    nt = sum(1 for n in r.into if n[0] == 'track'); report(f'mesh_T{T}', sel, nt, nt)
for gw, gh, T in [(2,2,4),(2,2,3),(2,2,2),(2,1,4),(2,1,2),(1,2,2)]:
    r = ClusterRRG(CON, gw, gh, T)
    wires = [n for n in r.into if n[0] == 'track']
    wl = sum(abs(r.gcenter(n[1])[0]-r.gcenter(n[2])[0]) + abs(r.gcenter(n[1])[1]-r.gcenter(n[2])[1]) for n in wires)
    # Local/sink wires to a shared switch: each PE's locals and sinks travel to the group centre.
    loc = sum((r.nlocals(c)+r.nsinks(c)) * (abs(r.pos(c)[0]-r.gcenter(r.group[c])[0]) + abs(r.pos(c)[1]-r.gcenter(r.group[c])[1])) for c in range(r.n))
    report(f'g{gw}x{gh}_T{T}', r.sel, len(wires), wl + loc)
    ws = sorted(set(r.sel[k] for k in r.sel if k[0]=='ipin')); print('   sink widths', ws, ' wire widths', sorted(set(r.sel[k] for k in r.sel if k[0]=='track')))

for T in (2, 3):
    r0 = ClusterRRG(CON, 2, 2, T); pairs = []
    for c in range(r0.n):
        for d in ('east', 'south'):
            nb = r0.neighbour(c, d)
            if nb is not None and r0.group[nb] != r0.group[c]: pairs.append((c, nb))
    r = ClusterRRG(CON, 2, 2, T, direct=pairs)
    wires = [n for n in r.into if n[0] in ('track', 'direct')]
    report(f'g2x2_T{T}+dir', r.sel, len(wires), 0)
