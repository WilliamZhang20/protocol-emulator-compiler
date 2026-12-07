"""Remap the held-out 3x6/18-active mix with all shifters ABI-encodable.

Run with SPATIAL_FRONTEND/SPATIAL_CIRCT_LIB configured, and optionally set
ABI_3X6_RUN_DIR to keep generated inputs and the results outside this tree.
"""
import json, os, sys, time
from pathlib import Path
root=Path(__file__).resolve().parents[2]
run_dir=Path(os.environ.get('ABI_3X6_RUN_DIR','/tmp/mesh_3x6_abi'))
os.environ.setdefault('SPATIAL_STUDY_OUTPUT',str(run_dir/'study'))
os.environ.setdefault('SPATIAL_COMBO_DIR',str(run_dir/'combos3'))
sys.path.insert(0,str(root/'backend'))
sys.path.insert(0,str(root/'experiments/arch_study'))
from hardware.architecture import make_contract, PAD_TO_SAMPLE
from groups_rrg import GroupsRRG
from sweep import designs, combo_designs, try_map
windows=[]
for r in range(2):
    for c in range(5): windows.append([r*6+c,r*6+c+1,(r+1)*6+c,(r+1)*6+c+1])
kinds=['logic','timer','timer','timer','timer','io','timer','crc','shifter','timer','shifter','io','io','shifter','shifter','logic','timer','logic']
contract=make_contract(3,6,kinds,[1]*18,7,'mesh_3x6_sh4tc7_io3_abi_win_T2',actor=True,merged_tc=True,
    group={'w':2,'h':2,'T':2,'split':1,'overlap':True,'cells':windows})
contract['latency']=dict(contract['latency'],pad_to_sample=PAD_TO_SAMPLE)
contract['host']={'held_status':True}
contract['layout']=dict(contract['layout'],actor=dict(contract['layout']['actor'],registered=True))
rrg=GroupsRRG(contract,windows,2,1,name=contract['name'])
print('target',contract['name'],'shifters',[i for i,k in enumerate(kinds) if k=='shifter'],'windows',len(windows),'links',len(rrg.adj)*rrg.T,flush=True)
singles=designs()
combos=combo_designs(1000,13,'3',fit_resources=False)
all_designs={**singles,**combos}
print('designs',len(all_designs),'singles',len(singles),'heldout',len(combos),flush=True)
results={}; t0=time.time()
for i,(name,d) in enumerate(all_designs.items(),1):
    r=try_map(rrg,[d],400)
    results[name]=r
    if i%25==0 or not r['ok']:
        print(i,name,r,flush=True)
path=run_dir/'map_results.json'
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps({'target':contract['name'],'n':len(results),'mapped':sum(x['ok'] for x in results.values()),'elapsed_s':round(time.time()-t0,1),'results':results},indent=1)+'\n')
print('wrote',path,'mapped',sum(x['ok'] for x in results.values()),'of',len(results),'seconds',round(time.time()-t0,1),flush=True)
