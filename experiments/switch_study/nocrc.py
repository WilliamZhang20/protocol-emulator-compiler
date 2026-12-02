# Does every A3B program still place and route with the second CRC (cell 8) removed?
import sys, copy
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend')); sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from sweep import design_of, CON
from hardware.architecture import RRG
from mapping.router import compile_designs, MapError
from fabric_corpus import MUST_COMPILE_LOGIC
con = copy.deepcopy(CON)
con['cells'][8] = copy.deepcopy(con['cells'][0])      # 'none': switch only
con['name'] = 'mesh_3x5_A3B_nocrc8'
ok = 0
for n in sorted(MUST_COMPILE_LOGIC):
    try:
        r = compile_designs(con, [design_of(n)]); ok += 1
        print(n, 'ok', r['tracks_used'], r['max_hops'], flush=True)
    except MapError as e:
        print(n, 'FAIL', e.cls, str(e)[:90], flush=True)
print(f'{ok}/{len(MUST_COMPILE_LOGIC)} with cell 8 switch-only')
