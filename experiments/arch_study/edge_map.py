"""Routable workloads of the edge-io revisions (RTL branches exp/edge-io*).

  python3 experiments/arch_study/edge_map.py OUT.json [COMBOS_DIR] [--jobs N] [--tries T]

For the line (candidate 4, io cells in the grid), revision A (the same io
at the edge, cells 8 and 11 empty) and revision B (timers in cells 8 and
11): every single program of the fabric corpus and every program of the
held-out combination corpus (arch_study/combos3: 1,000 random two- and
three-protocol programs) is lowered for that contract and placed and
routed as build.py would (first routed placement within T tries). The
result per contract: programs mapped, failures by class (pins: the
program needs more chip pins than the contract bonds; resources: the
netlist's demand exceeds the cells; routing: no placement routed), and
the names of the programs each revision gains or loses.

Chip pins: hardware/chip_pins.py (as build.py assigns them).
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'backend'))
sys.path.insert(0, str(HERE))

from build import plan, model_ir, FRONTEND                         # noqa: E402
from lowering.frontend import lower, LowerError                     # noqa: E402
from mapping.router import MapError, compile_designs                 # noqa: E402
from lowering.parallel import expand                                # noqa: E402
from hardware.edge_targets import edge_contracts                    # noqa: E402
from hardware.chip_pins import assign_pins, PinError                # noqa: E402

EXAMPLES = HERE.parents[1] / 'examples'
SINGLES = ['i2c_target', 'i2c_uart_tx', 'jtag', 'loopback', 'memory_bandwidth', 'memory_bandwidth_bit2',
           'memory_bandwidth_fast', 'protocol_control', 'protocol_control_controller',
           'protocol_control_extended_actor', 'protocol_control_extended_actor_fast', 'ps2', 'spi',
           'stored_bytes', 'swd', 'uart', 'usb', 'ethernet_tx_coded', 'crc_link_trace', 'usb_device_rx',
           'usb_device', 'usb_device_in', 'ethernet_rx', 'i2c_target_rw', 'spi_target', 'ps2_host',
           'uart_pair_tx', 'uart_pair_rx', 'uart_trio']


def source(name):
    for p in (EXAMPLES / f'{name}.spt', EXAMPLES / 'fabric' / f'{name}.spt'):
        if p.exists():
            return p
    raise FileNotFoundError(name)


def one(args):
    """build.py's compile path (expand, lower, compile, the LUT-lowering
    retry) with a bounded placement search: tries placements, no extra pools."""
    cname, src, tries = args
    contract = next(c for c in edge_contracts() if c['name'] == cname)
    t0 = time.time()
    try:
        p = plan(FRONTEND, src)
        ir = model_ir(FRONTEND, src)
        ir, _ = expand(ir, FRONTEND)
        static = all(c['contexts'] == 1 for c in contract['cells'])
        design = lower(ir, Path(src).stem, p['pins'], contract, static_control=static)
        assign_pins(design, p['pins'], contract['chip_pins'])
        try:
            compile_designs(contract, [design], tries=tries, extra_tries=0)
        except MapError:
            design = lower(ir, Path(src).stem, p['pins'], contract, prefer_lut=True, static_control=static)
            assign_pins(design, p['pins'], contract['chip_pins'])
            compile_designs(contract, [design], tries=tries, extra_tries=0)
        return dict(ok=True, s=round(time.time() - t0, 1))
    except (LowerError, MapError, PinError) as e:
        return dict(ok=False, cls=getattr(e, 'cls', 'lower'), why=str(e)[:160], s=round(time.time() - t0, 1))
    except Exception as e:                       # noqa: BLE001 - recorded, not hidden
        return dict(ok=False, cls='error', why=f'{type(e).__name__}: {e}'[:160])


def main():
    out = Path(sys.argv[1])
    combos = Path(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith('--') else None
    jobs = int(sys.argv[sys.argv.index('--jobs') + 1]) if '--jobs' in sys.argv else 32
    tries = int(sys.argv[sys.argv.index('--tries') + 1]) if '--tries' in sys.argv else 60
    progs = {n: str(source(n)) for n in SINGLES}
    if combos:
        progs.update({p.stem: str(p) for p in sorted(combos.glob('*.spt'))})
    work = [(c['name'], src, tries) for c in edge_contracts() for src in progs.values()]
    names = [n for c in edge_contracts() for n in progs]
    with ProcessPoolExecutor(jobs) as ex:
        results = list(ex.map(one, work, chunksize=4))
    res = {}
    for (cname, _, _), name, r in zip(work, names, results):
        res.setdefault(cname, {})[name] = r
    summary = {}
    for cname, rs in res.items():
        fails = {}
        for r in rs.values():
            if not r['ok']:
                fails[r['cls']] = fails.get(r['cls'], 0) + 1
        single = [n for n in SINGLES if rs[n]['ok']]
        summary[cname] = dict(mapped=sum(r['ok'] for r in rs.values()), programs=len(rs),
                              singles_mapped=len(single), failures=fails)
    base = res['mesh_3x5_sh4tc5_win']
    for cname, rs in res.items():
        summary[cname]['gained_vs_line'] = sorted(n for n in rs if rs[n]['ok'] and not base[n]['ok'])
        summary[cname]['lost_vs_line'] = sorted(n for n in rs if base[n]['ok'] and not rs[n]['ok'])
    json.dump(dict(summary=summary, results=res, tries=tries), open(out, 'w'), indent=1)
    for cname, s in summary.items():
        print(f"{cname}: mapped {s['mapped']}/{s['programs']} (singles {s['singles_mapped']}/{len(SINGLES)}), "
              f"failures {s['failures']}, gained {len(s['gained_vs_line'])}, lost {len(s['lost_vs_line'])}")


if __name__ == '__main__':
    main()
