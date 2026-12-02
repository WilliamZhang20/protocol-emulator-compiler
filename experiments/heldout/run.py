#!/usr/bin/env python3
"""Held-out protocol coverage matrix: generate protocols from a family's
parameter space, compile them for a contract, run them at the mesh pins
against reference peers, and classify every failure (ACTOR_FABRIC.md
section 16):

  language  the frontend rejects the program (.spt cannot say it)
  hardware  proven: the lowering or mapper counts too few resources, or an
            exact router (SAT) finds no routing on the N best placements
            within K steps (bounds reported; not a proof over every
            placement)
  mapping   the compiler fails but the exact router finds a routing (a
            hand-checkable configuration exists), or the lowering refuses
            something the hardware has
  timing    it compiles but fails at the pins (late or wrong edge: see the
            peer's problems)

Also records spare capacity per kind: cells used / cells of that kind,
LUTs used, track segments used.

usage: run.py FAMILY N [--seed S] [--contract mesh_3x5_A3G] [--out DIR]
"""
import argparse, collections, importlib, json, os, random, subprocess, sys, tempfile, traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'backend')); sys.path.insert(0, str(HERE.parent / 'switch_study'))
import sys as _target_sys
import pathlib as _target_path
_target_sys.path.insert(0, str(_target_path.Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import blank_fill_meshes, logic_meshes
from build import plan, FRONTEND
from lowering.frontend import LowerError, lower, model_ir
from mapping.router import MapError, compile_designs, hexfile, make_arch, Netlist, Placement, Problem, candidates

RTL = Path(os.environ.get('RTL_ROOT', HERE.parents[2] / 'protocol-emulator'))
TOOLS = RTL / '.tools/oss-cad-suite/bin'


def compile_one(con, src, out):
    """-> (class or None, message, result)"""
    try:
        p = plan(FRONTEND, src)
        ir = model_ir(FRONTEND, src)
    except LowerError as e:
        return 'language', str(e), None
    static = all(c['contexts'] == 1 for c in con['cells'])
    try:
        d = lower(ir, src.stem, p['pins'], con, static_control=static)
    except LowerError as e:
        return ('hardware' if e.cls == 'hardware' else 'mapping'), str(e), None
    try:
        try:
            r = compile_designs(con, [d])
        except MapError:
            d = lower(ir, src.stem, p['pins'], con, prefer_lut=True, static_control=static)
            r = compile_designs(con, [d])
    except (MapError, LowerError) as e:
        cls = getattr(e, 'cls', str(e).split(':')[0])
        if cls in ('resources', 'rules', 'hardware'):
            return 'hardware', str(e), None
        return exact_verdict(con, d, str(e))
    from build import build
    bits, p, iface, r = build(con, src)
    Path(f'{out}.hex').write_text(hexfile(con, bits))
    Path(f'{out}.plan.json').write_text(json.dumps(p, indent=1) + '\n')
    Path(f'{out}.mesh.json').write_text(json.dumps(iface, indent=1) + '\n')
    return None, 'compiled', r


def exact_verdict(con, d, msg, N=10, K=10):
    from exact import exact
    arch = make_arch(con); nl = Netlist([d]); pl = Placement(arch, nl)
    for i, (binding, wl, how) in enumerate(candidates(pl, 20, 4000, 3000)):
        if i >= N:
            break
        ok, why = exact(arch, Problem(arch, nl, pl, binding).nets, K=K)
        if ok:
            return 'mapping', f'{msg}; exact router routes placement {i} (K={K})', None
    return 'hardware', f'{msg}; exact router: no routing on the {N} best placements within K={K}', None


def spare(con, r):
    nl, binding = r['netlist'], r['binding']
    have = collections.Counter(c['kind'] for c in con['cells'])
    used = collections.Counter(nl.blocks[b]['kind'] for b in binding)
    luts = sum(len(v['luts']) for v in nl.blocks.values() if v['kind'] == 'logic' and v.get('mode') != 'control')
    return {'cells': {k: f'{used.get(k, 0)}/{n}' for k, n in sorted(have.items()) if k != 'none'},
            'luts': luts, 'tracks': r['tracks_used']}


def pins(stem, log):
    env = dict(os.environ, PATH=f"{TOOLS}:" + os.environ['PATH'].replace(f"{RTL}/.venv/bin:", ''))
    cmd = ['timeout', '1800', 'make', '-s', '-C', str(RTL / 'test'), '-f', 'Makefile.mesh', 'SIM=icarus',
           f'COCOTB_CONFIG={TOOLS}/cocotb-config', f'MESH={stem}', f'SIM_BUILD=sim_build/heldout-{Path(stem).name}',
           f'COCOTB_RESULTS_FILE={Path(log).with_suffix(".xml")}']   # parallel runs must not share results.xml
    with open(log, 'w') as f:
        rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
    text = Path(log).read_text()
    ok = rc == 0 and 'FAIL=0' in text
    probs = [l.strip() for l in text.splitlines() if 'problem' in l.lower() or 'failed' in l.lower() or 'expected' in l.lower()]
    return ok, probs[:4]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('family'); ap.add_argument('n', type=int)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--contract', default='mesh_3x5_A3G')
    ap.add_argument('--out', type=Path, default=Path('heldout_out'))
    ap.add_argument('--specs', help='JSON list of explicit specs instead of sampling')
    ap.add_argument('--held-status', action='store_true',
                    help='the contract with host-readable holding registers (RTL experiment/held-status)')
    a = ap.parse_args()
    fam = importlib.import_module(a.family)
    con = next(c for c in logic_meshes() + blank_fill_meshes() if c['name'] == a.contract)
    if a.held_status:
        con = dict(con, host={'held_status': True})
    a.out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(a.seed)
    specs = json.loads(a.specs) if a.specs else [fam.sample(rng) for _ in range(a.n)]
    rows = []
    for s in specs:
        nm = fam.name(s)
        src = a.out / f'{nm}.spt'
        src.write_text(fam.program(s, random.Random(nm)))
        stem = a.out / f'{nm}.{a.contract}'
        try:
            cls, msg, r = compile_one(con, src, stem)
        except Exception as e:
            cls, msg, r = 'mapping', 'compiler crashed: ' + ''.join(traceback.format_exception_only(e)).strip()[:300], None
        row = {'name': nm, 'spec': s}
        if cls is None:
            row['spare'] = spare(con, r)
            ok, probs = pins(str(stem), a.out / f'{nm}.log')
            row['class'] = 'pass' if ok else 'timing'
            if not ok:
                row['why'] = probs
        else:
            row['class'], row['why'] = cls, msg
        rows.append(row)
        print(json.dumps(row), flush=True)
    (a.out / f'{a.family}.{a.contract}.json').write_text(json.dumps(rows, indent=1))
    print('SUMMARY', dict(collections.Counter(r['class'] for r in rows)))


if __name__ == '__main__':
    main()
