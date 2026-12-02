#!/usr/bin/env python3
"""Compare Rust window geometry and selector ordering to the existing model."""
import copy
import json
import os
import subprocess
import tempfile
from pathlib import Path

from hardware.targets import logic_meshes
from hardware.overlap import OverlapGeometry

ROOT = Path(__file__).resolve().parent.parent
BIN = Path(os.environ.get('SPATIAL_GEOMETRY_BIN', ROOT / 'target/debug/spatial'))


def python_geometry(contract):
    g = OverlapGeometry(contract)
    wires = sorted(g.widx, key=g.widx.get)
    return {'schema': 'fabric.overlap.geometry.v1',
            'groups': [list(x) for x in g.groups],
            'wires': [list(x) for x in wires],
            'sink_sources': [[list(x) for x in g.slist[i]] for i in range(g.n)],
            'wire_sources': [[list(x) for x in g.wlist[w]] for w in wires]}


def main():
    base = next(x for x in logic_meshes() if x['name'] == 'mesh_3x5_A3H_win')
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / 'contract.json'
        layouts = [base['layout']['group']['cells'],
                   [[0, 1, 5, 6], [2, 3, 7, 8], [4, 9],
                    [5, 6, 10, 11], [7, 8, 12, 13], [9, 14]]]
        for cells in layouts:
            for tracks in (1, 2, 3):
                for split in range(tracks + 1):
                    contract = copy.deepcopy(base)
                    contract['layout']['group'].update(cells=cells, T=tracks, split=split)
                    p.write_text(json.dumps(contract))
                    out = subprocess.check_output([str(BIN), 'model-overlap', str(p)], text=True)
                    assert json.loads(out) == python_geometry(contract), (cells, tracks, split)
        contract['layout']['group']['cells'][0] = [0, 0]
        p.write_text(json.dumps(contract))
        assert subprocess.run([str(BIN), 'model-overlap', str(p)], capture_output=True).returncode != 0
    print('PASS Rust window geometry: exact selector ordering, 18 layout/track/split cases and invalid contract')


if __name__ == '__main__':
    main()
