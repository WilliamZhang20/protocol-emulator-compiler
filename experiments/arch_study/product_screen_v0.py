import ctypes, json, os, re, subprocess, sys, time
from pathlib import Path
root=str(Path(__file__).resolve().parents[2])
ctypes.CDLL(os.environ.get('SPATIAL_Z3_LIB', '/scratch/wzhang20/eda/fabric3x6_abi/py/z3/lib/libz3.so.4'), mode=ctypes.RTLD_GLOBAL)
run0=subprocess.run
def safe_run(*args, **kwargs):
    env=dict(os.environ if kwargs.get('env') is None else kwargs['env'])
    env.pop('LD_LIBRARY_PATH', None)
    kwargs['env']=env
    return run0(*args, **kwargs)
subprocess.run=safe_run
sys.path[:0]=[root+'/backend',root+'/experiments/arch_study']
from sweep import designs, PROGRAMS, try_map
from hardware.targets import logic_meshes
from hardware.architecture import make_contract, PAD_TO_SAMPLE
from groups_rrg import GroupsRRG
# Candidate 4 exactly as implemented in the RTL/compiler target.
w5=[[0,1,5,6],[1,2,6,7],[2,3,7,8],[3,4,8,9],[5,6,10,11],[6,7,11,12],[7,8,12,13],[8,9,13,14]]
c4=logic_meshes()[1]
r4=GroupsRRG(c4,w5,2,1,name=c4['name'])
# Leading ABI-correct 3x6 mix from the held-out mapping experiment.
w6=[[r*6+c,r*6+c+1,(r+1)*6+c,(r+1)*6+c+1] for r in range(2) for c in range(5)]
k6=['logic','timer','timer','timer','timer','io','timer','crc','shifter','timer','shifter','io','io','shifter','shifter','logic','timer','logic']
c6=make_contract(3,6,k6,[1]*18,7,'mesh_3x6_sh4tc7_io3_abi_win_T2',actor=True,merged_tc=True,group={'w':2,'h':2,'T':2,'split':1,'overlap':True,'cells':w6})
c6['latency']=dict(c6['latency'],pad_to_sample=PAD_TO_SAMPLE)
c6['host']={'held_status':True}; c6['layout']=dict(c6['layout'],actor=dict(c6['layout']['actor'],registered=True))
r6=GroupsRRG(c6,w6,2,1,name=c6['name'])
# Regression-derived single programs plus explicitly selected concurrent mixes.
all_singles=designs()
combo=json.load(open(root+'/experiments/arch_study/combo_designs3.json'))
concurrent=['combo_srx16_srx64_stx23','combo_stx23_stx16_srx37','combo_srx64_stx64_srx16','combo_srx37_spi1h8_stx37']
assert all(n in combo for n in concurrent)
workloads={**all_singles, **{n:combo[n] for n in concurrent}}
results={}
for arch,rrg in [('candidate4_3x5',r4),('generic_3x6_abi',r6)]:
    results[arch]={}
    for i,(name,d) in enumerate(workloads.items(),1):
        x=try_map(rrg,[d],400)
        results[arch][name]={'ok':x['ok'],'class':x.get('cls'),'reason':x.get('why'),'tries':x.get('tried',0)}
        print(arch,i,len(workloads),name,results[arch][name],flush=True)
out={'label':'regression-derived exploratory screen; not product-approved or weighted','candidate4_target':c4['name'],'expanded_target':c6['name'],'single_programs':PROGRAMS,'concurrent_cases':concurrent,'n':len(workloads),'results':results}
p=root+'/experiments/arch_study/product_screen_v0.json'
open(p,'w').write(json.dumps(out,indent=2)+'\n')
print('WROTE',p,flush=True)
