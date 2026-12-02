"""Interconnect area and configuration bits per switch variant, from the
calibrated selector model (switch_study/mux_cal.txt: a w:1 selector's logic
plus ceil(log2 w) latches; within 1.4 % of synthesis on the real switch)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'switch_study'))
import math
cal = [tuple(map(float, l.split())) for l in open(Path(__file__).resolve().parents[1] / 'switch_study' / 'mux_cal.txt')]


def sel_area(w):
    if w <= 1:
        return 0.0, 0
    bits = math.ceil(math.log2(w))
    pts = [(c[0], c[2]) for c in cal]
    for (w0, a0), (w1, a1) in zip(pts, pts[1:]):
        if w0 <= w <= w1:
            logic = a0 + (a1 - a0) * (w - w0) / (w1 - w0); break
    else:
        logic = pts[-1][1] * w / pts[-1][0]
    return logic + bits * 27.216, bits


def report(rrg):
    a = b = 0; nsink = nwire = 0
    for n, w in rrg.sel.items():
        x, y = sel_area(w); a += x; b += y
        nsink += n[0] == 'ipin'; nwire += n[0] == 'track'
    return dict(selectors=len(rrg.sel), sinks=nsink, wire_selectors=nwire, cfg_bits=b, area_um2=round(a),
                max_sink=max(w for n, w in rrg.sel.items() if n[0] == 'ipin'),
                levels=round(math.log2(max(rrg.sel.values())), 1))


if __name__ == '__main__':
    from variants import variants
    base = None
    for k, r in variants().items():
        x = report(r); base = base or x
        print(f"{k:18s} selectors {x['selectors']:4d} cfg bits {x['cfg_bits']:5d} ({x['cfg_bits']-base['cfg_bits']:+d})  "
              f"area {x['area_um2']/1000:6.1f}k um2 ({(x['area_um2']-base['area_um2'])/1000:+.1f}k)  widest sink {x['max_sink']}:1")
