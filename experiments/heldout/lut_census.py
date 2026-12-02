"""RipTide question: what share of the logic cells' LUTs is control glue
(1-2 input gates, steers) on a contract's workload (docs/PROGRAMMING_MODEL.md)."""
import sys, json, collections, itertools
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'switch_study'))
import sys as _target_sys
import pathlib as _target_path
_target_sys.path.insert(0, str(_target_path.Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
from build import build
from sweep import SRCS
from fabric_corpus import MUST_COMPILE_LOGIC
CON = next(c for c in logic_meshes() if c['name'] == 'mesh_3x5_A3G')
sel = CON['kinds']['logic']['select']
print('select enc', sel, 'enable', CON['kinds']['logic']['enable'])

def classify(l):
    s = l['select']; t = int(l['truth']) & 0xffff
    # real inputs: positions whose value affects truth
    real = []
    for i in range(4):
        if s[i] == sel['zero']: continue
        dep = any(((t >> a) & 1) != ((t >> (a ^ (1 << i))) & 1) for a in range(16))
        if dep: real.append(i)
    n = len(real)
    # project truth onto real inputs (others at 0 / their actual select irrelevant)
    tt = 0
    for a in range(1 << n):
        idx = sum(((a >> j) & 1) << real[j] for j in range(n))
        tt |= ((t >> idx) & 1) << a
    gated = l['enable'] != CON['kinds']['logic']['enable']['always']
    selfq = [i for i in real if sel['q_first'] <= s[i] < sel['q_first'] + 4]
    if n == 0: c = 'const'
    elif n == 1: c = 'wire' if tt == 2 else 'not'
    elif n == 2: c = {8: 'and', 14: 'or', 6: 'xor', 9: 'xnor', 1: 'nor', 7: 'nand'}.get(tt, 'and-not')
    elif n == 3 and tt in (0xCA, 0xAC, 0xE4, 0xD8, 0xB8, 0xE2): c = 'mux'
    else: c = f'{n}-input'
    return c, gated, n

tot = collections.Counter(); per = {}
for name in sorted(MUST_COMPILE_LOGIC):
    bits, p, iface, r = build(CON, SRCS[name])
    nl = r['netlist']; cnt = collections.Counter(); ctl = 0
    for b, v in nl.blocks.items():
        if v['kind'] != 'logic': continue
        if v.get('mode') == 'control': ctl += 1; continue
        for l in v['luts']:
            c, g, n = classify(l)
            cnt[c + ('+en' if g else '')] += 1
    tot.update(cnt); tot['control-tiles'] += ctl
    print(f'{name:34} ctl={ctl} {dict(cnt)}', flush=True)
print('TOTAL', dict(tot))
