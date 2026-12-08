#!/usr/bin/env python3
"""Compile a .spt program for the reorganised fabric: lower (fabric_lower),
place, route, emit and check (fabric_map), and write what the RTL
repository's mesh runner (test/cocotb_tests/test_mesh_compiled.py) needs:

  NAME.hex        the configuration vector ($readmemh, 32-bit words)
  NAME.plan.json  the source's tests (`spatial test-plan`)
  NAME.mesh.json  the mesh parameters and the program's interface: which
                  mesh port each host stream uses
  NAME.load.json  the host's load sequence (hardware/load_sequence.py):
                  every host replays it instead of re-deriving the load

Pads are the plan's logical pins, so the plan's peers and wires attach to
the same numbers the configuration drives.
"""
import json
import subprocess
from pathlib import Path

from hardware.architecture import verilog_params
from hardware.chip_pins import PinError, assign_pins, remap_plan
from hardware.load_sequence import load_sequence
from lowering.frontend import LowerError, lower, model_ir
from lowering.parallel import expand, lower_test_plan
from mapping.router import MapError, compile_designs, hexfile

HERE = Path(__file__).resolve().parent
FRONTEND = HERE.parent / 'target/debug/spatial'


def plan(frontend, source):
    out = subprocess.run([str(frontend), 'test-plan', str(source)], capture_output=True, text=True)
    if out.returncode:
        raise LowerError('compiler', f'test-plan: {out.stderr.strip()[:300]}')
    return json.loads(out.stdout)


def host_plans(contract, design, r):
    """Resolve each function's host plan against the placement: a host
    event becomes its index (mesh.v host_ev), a waited tile output its
    sticky flag (cell, local), a parameter write its cell and register."""
    nl, binding, name = r['netlist'], r['binding'], design['name']
    out = {}
    for fn, plan in design['functions'].items():
        steps = []
        for st in plan['steps']:
            st = dict(st)
            if st['op'] == 'fire':
                st['index'] = nl.host_events.index(f'{name}/{st["event"]}')
            elif st['op'] == 'wait':
                tile, local = st['signal'].rsplit('.', 1)
                cell = binding[f'{name}/{tile}']
                kind = nl.blocks[f'{name}/{tile}']['kind']   # a counter may sit in a timer cell (merged_tc)
                st['flag'] = 4 * cell + contract['kinds'][kind]['locals'].index(local)
            elif st['op'] == 'param':
                cell = binding[f'{name}/{st["tile"]}']
                kind = nl.blocks[f'{name}/{st["tile"]}']['kind']
                st['cell'] = cell
                st['addr'] = contract['registers'][kind][st['reg']]['reg']
            steps.append(st)
        out[fn] = dict(plan, steps=steps)
    return out


def build(contract, source, frontend=FRONTEND):
    """Returns (vector bits, plan, interface, compile result)."""
    p = plan(frontend, source)
    ir = model_ir(frontend, source)
    ir, parallel_receivers = expand(ir, frontend)
    p = lower_test_plan(p, parallel_receivers)
    # A fabric without contexted switches (ACTOR_FABRIC.md): machines become
    # LUT state machines on static routes.
    static = all(c['contexts'] == 1 for c in contract['cells'])
    chip = contract.get('chip_pins')
    narrow = False
    try:
        design = lower(ir, Path(source).stem, p['pins'], contract, static_control=static)
        if chip:
            narrow = assign_pins(design, p['pins'], chip)
        try:
            r = compile_designs(contract, [design])
        except MapError:
            # Try the existing alternative register lowering, when available.
            if not any(c['kind'] == 'logic' for c in contract['cells']):
                raise
            design = lower(ir, Path(source).stem, p['pins'], contract, prefer_lut=True, static_control=static)
            if chip:
                narrow = assign_pins(design, p['pins'], chip)
            r = compile_designs(contract, [design])
    except PinError as error:
        raise LowerError('hardware', str(error)) from error
    except (LowerError, MapError) as error:
        # A count may prove this generated schedule does not fit, but the
        # high-level operation has other possible implementations. Never
        # turn a single schedule's resource failure into a chip-wide proof.
        if parallel_receivers and error.cls in ('hardware', 'resources'):
            raise LowerError('compiler', f'parallel_receive: selected schedule does not fit ({error}); alternative schedules not searched') from error
        raise
    name = design['name']
    streams = {}
    for i in ir['items']:
        if i['kind'] != 'stream':
            continue
        if i['name'] in design.get('held_streams', {}):
            # one byte at a time into the shifter's holding register (param 7)
            streams[i['name']] = {'port': 'held', 'cell': r['binding'][f'{name}/{design["held_streams"][i["name"]]}']}
        elif i['from'].get('name') == 'host':
            nl = r['netlist']
            to2 = nl.words and nl.words.get('tx2_shifter') == f'{name}/{i["to"]["name"]}'
            streams[i['name']] = {'port': 'reader2' if to2 else 'reader'}
        else:
            sh = f'{name}/{i["from"]["name"]}'
            nl = r['netlist']
            if nl.words and nl.words.get('rx_shifter') == sh:
                streams[i['name']] = {'port': 'writer'}
            elif nl.words and nl.words.get('rx2_shifter') == sh:
                streams[i['name']] = {'port': 'writer2'}
            else:
                streams[i['name']] = {'port': 'host', 'cell': r['binding'][sh]}
    interface = {'contract': contract['name'], 'params': verilog_params(contract), 'streams': streams,
                 'clock_hz': p['clock_hz']}
    if narrow:
        # Split pads (hardware/chip_pins.py): the host runs the link in
        # nibble mode, and the test plan's pins move with the assignment.
        interface['narrow'] = True
        p = remap_plan(p, design)
    if parallel_receivers:
        interface['parallel_receivers'] = parallel_receivers
    if design.get('functions'):
        interface['functions'] = host_plans(contract, design, r)
    return r['bits'], p, interface, r


def write(contract, source, stem, frontend=FRONTEND):
    bits, p, interface, r = build(contract, source, frontend)
    stem = str(stem)
    Path(stem + '.hex').write_text(hexfile(contract, bits))
    Path(stem + '.plan.json').write_text(json.dumps(p, indent=1) + '\n')
    Path(stem + '.mesh.json').write_text(json.dumps(interface, indent=1) + '\n')
    seq = load_sequence(contract, bits, interface.get('narrow', False))
    Path(stem + '.load.json').write_text(json.dumps(seq, indent=1) + '\n')
    return r


def contract_named(name_or_path):
    """A contract by name (fabric_arch.logic_meshes()) or from a JSON file."""
    from hardware.architecture import logic_meshes
    from hardware.edge_targets import edge_contracts
    for c in logic_meshes() + edge_contracts():
        if c['name'] == name_or_path:
            return c
    p = Path(name_or_path)
    if p.suffix == '.json' and p.is_file():
        return json.loads(p.read_text())
    raise SystemExit(f'error: no contract named {name_or_path}; known: '
                     + ', '.join(c['name'] for c in logic_meshes()))


if __name__ == '__main__':
    import argparse
    import sys
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('contract', help='contract name (e.g. mesh_3x5_A3G) or a contract JSON file')
    ap.add_argument('source', type=Path)
    ap.add_argument('stem', type=Path, help='output path without suffix')
    ap.add_argument('--frontend', type=Path, default=FRONTEND)
    a = ap.parse_args()
    contract = contract_named(a.contract)
    try:
        r = write(contract, a.source, a.stem, a.frontend)
    except (LowerError, MapError) as e:
        # One line per failure, its class first (FABRIC_REORG.md: hardware =
        # proven by counting; compiler = not lowered yet; routing = heuristic).
        print(f'error: {e}', file=sys.stderr)
        sys.exit(1)
    nl, binding = r['netlist'], r['binding']
    print(f'  {contract["name"]}: placed ({r["seed"]}, placement {r["tried"]} tried), '
          f'{r["tracks_used"]} track segments, longest route {r["max_hops"]} hops, check passed')
    for b, cell in sorted(binding.items(), key=lambda x: x[1]):
        print(f'    cell {cell:2d}  {nl.blocks[b]["kind"]:8s} {b.split("/", 1)[-1]}')
