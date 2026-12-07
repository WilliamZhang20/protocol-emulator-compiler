"""Place and route the A3H workload on each switch variant (README.md).

  python3 arch_study/sweep.py single  [variant ...]    every chip program alone
  python3 arch_study/sweep.py combos  [variant ...]    held-out family 3 (seed 11, combos/)
  python3 arch_study/sweep.py combos2 [variant ...]    a second sample (seed 12, combos2/)

Designs are lowered exactly as fabric_build.build lowers them for A3H
(registered actors, latency balance; the prefer_lut retry when the first
lowering does not map on A3H itself). Placement and routing use the
variant's own graph (Placement(variant) and fabric_map.route), so a variant
is judged by what the placer and router find on it. A failure here is
heuristic: arch_study/exact_check.py decides placed problems exactly (SAT).
"""
import json
import os
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import plan, model_ir, FRONTEND
from lowering.frontend import lower
from mapping.router import Netlist, Placement, Problem, route, candidates, MapError, compile_designs, route_hops
from variants import A3H, variants

HERE = Path(__file__).resolve().parent
STUDY_OUT = Path(os.environ.get('SPATIAL_STUDY_OUTPUT', HERE))
EXAMPLES = HERE.parents[1] / 'examples'
PROGRAMS = ['crc_link_trace', 'ethernet_rx', 'ethernet_tx_coded', 'i2c_target', 'i2c_target_rw', 'i2c_uart_tx',
            'i3c_sdr_target',
            'jtag', 'loopback', 'memory_bandwidth', 'memory_bandwidth_bit2', 'memory_bandwidth_fast',
            'protocol_control', 'protocol_control_controller', 'protocol_control_extended_actor',
            'protocol_control_extended_actor_fast', 'ps2', 'ps2_host', 'spi', 'spi_target', 'stored_bytes', 'swd',
            'uart', 'uart_pair_rx', 'uart_pair_tx', 'uart_trio', 'usb', 'usb_device', 'usb_device_in',
            'usb_device_rx']


def source(name):
    for p in (EXAMPLES / f'{name}.spt', EXAMPLES / 'fabric' / f'{name}.spt'):
        if p.exists():
            return p
    raise FileNotFoundError(name)


def designs():
    out = {}
    for n in PROGRAMS:
        src = source(n)
        p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
        d = lower(ir, src.stem, p['pins'], A3H, static_control=True)
        try:
            compile_designs(A3H, [d], tries=60, extra_tries=0)
        except MapError:
            d = lower(ir, src.stem, p['pins'], A3H, prefer_lut=True, static_control=True)
        out[n] = d
    return out


def combo_designs(n=300, seed=11, tag='', fit_resources=True):
    """Held-out family 3 (heldout/combo_family.py) programs that fit A3H's
    PEs, written to arch_study/combos/ (reproducible: seed, count)."""
    import random
    sys.path.insert(0, str(HERE.parent / 'heldout'))
    import combo_family as cf
    from lowering.frontend import LowerError
    out_dir = Path(os.environ.get('SPATIAL_COMBO_DIR', STUDY_OUT / f'combos{tag}'))
    cache = STUDY_OUT / f'combo_designs{tag}.json'
    if cache.exists():
        return json.loads(cache.read_text())
    rrg = variants()['A3H']
    if out_dir.exists():                   # generated once; every variant reads the same files
        out = {}
        for src in sorted(out_dir.glob('*.spt')):
            p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
            out[src.stem] = lower(ir, src.stem, p['pins'], A3H, static_control=True)
        cache.write_text(json.dumps(out, separators=(',', ':')) + '\n')
        return out
    out_dir.mkdir()
    rng = random.Random(seed); seen = set(); out = {}
    while len(seen) < n:
        s = cf.sample(rng); nm = cf.name(s)
        if nm in seen:
            continue
        seen.add(nm)
        src = out_dir / f'{nm}.spt'; src.write_text(cf.program(s, rng))
        try:
            p = plan(FRONTEND, src); ir = model_ir(FRONTEND, src)
            d = lower(ir, src.stem, p['pins'], A3H, static_control=True)
            if fit_resources:
                Placement(rrg, Netlist([d]))
        except (LowerError, MapError):
            src.unlink(); continue
        out[nm] = d
    cache.write_text(json.dumps(out, separators=(',', ':')) + '\n')
    return out


def try_map(rrg, ds, tries):
    """First routed placement within `tries`: dict, or the failure."""
    try:
        nl = Netlist(ds)
        pl = Placement(rrg, nl)
    except MapError as e:
        return dict(ok=False, cls=e.cls, why=str(e)[:120], tried=0)
    n = 0; last = None; t0 = time.time()
    for binding, wl, how in candidates(pl, 20, 4000, 3000):
        n += 1
        if n > tries:
            break
        try:
            prob = Problem(rrg, nl, pl, binding)
            routed = route(rrg, prob)
        except MapError as e:
            last = e
            if e.cls == 'resources':
                return dict(ok=False, cls='resources', why=str(e)[:120], tried=n)
            continue
        used = {b for es in routed['trees'].values() for _, b in es if b[0] == 'track'}
        hops, _ = route_hops(routed)
        return dict(ok=True, tried=n, wires=len(used), hops=hops, s=round(time.time() - t0, 1))
    return dict(ok=False, cls=last.cls if last else 'placement', why=str(last)[:120] if last else 'no placement',
                tried=min(n, tries))


if __name__ == '__main__':
    mode = sys.argv[1]
    vs = variants()
    which = sys.argv[2:] or list(vs)
    ds = designs()
    res = {}
    if mode == 'single':
        jobs = [(n,) for n in PROGRAMS]; tries = 400
    elif mode == 'combos':                 # the held-out family (combos/*.spt, combo_designs)
        ds = combo_designs(); jobs = [(n,) for n in sorted(ds)]; tries = 400
    elif mode == 'combos3':                # redrawn sample, retaining resource-infeasible designs
        ds = combo_designs(1000, 13, '3', fit_resources=False); jobs = [(n,) for n in sorted(ds)]; tries = 400
    else:                                  # combos2: a second, larger sample (seed 12)
        ds = combo_designs(1000, 12, '2'); jobs = [(n,) for n in sorted(ds)]; tries = 400
    for v in which:
        res[v] = {}
        for job in jobs:
            r = try_map(vs[v], [ds[n] for n in job], tries)
            res[v]['+'.join(job)] = r
            print(v, '+'.join(job), r, flush=True)
    out = STUDY_OUT / f'sweep_{mode}_{"_".join(which).replace("|", "_")}.json'
    json.dump(res, open(out, 'w'), indent=1)
    print('wrote', out)
