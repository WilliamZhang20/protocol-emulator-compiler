import sys, json, collections
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend')); sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from sweep import design_of, CON
from hardware.architecture import RRG
from mapping.router import Netlist, Placement, candidates, Problem, route
from fabric_corpus import MUST_COMPILE_LOGIC
from pathlib import Path
base = RRG(CON)
print('chip cells:', collections.Counter(c['kind'] for c in CON['cells']))
peak = collections.Counter()
for name in sorted(MUST_COMPILE_LOGIC):
    d = design_of(name); nl = Netlist([d]); pl = Placement(base, nl)
    binding = None
    for b, wl, how in candidates(pl, 20, 4000, 3000):
        try:
            route(base, Problem(base, nl, pl, b)); binding = b; break
        except Exception:
            continue
    kinds = collections.Counter(base.kind(c) for c in set(binding.values()))
    for k, v in kinds.items(): peak[k] = max(peak[k], v)
    iface = json.loads(Path(__import__('os').environ.get('RTL_ROOT', '../protocol-emulator')) / f'experiments/grid_fabric/reorg/compiled/{name}.mesh_3x5_A3B.mesh.json'.read_text())
    st = {s: v['port'] for s, v in iface['streams'].items()}
    print(f'{name:38} {dict(kinds)}  streams {st}')
print('peak per kind:', dict(peak))
