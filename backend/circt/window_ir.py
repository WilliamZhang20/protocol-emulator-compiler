#!/usr/bin/env python3
"""Emit the window topology portion of a hardware contract as verified MLIR.

This is a topology-only bridge, not placement, routing, or bitstream generation.
"""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import contract_named


def emit(contract):
    group = contract['layout']['group']
    if not group.get('overlap'):
        raise ValueError('expected an overlapping-window contract')
    windows = ', '.join('[' + ', '.join(f'{cell} : i64' for cell in window) + ']'
                        for window in group['cells'])
    return ('module {\n  "spatial.window_topology"() {'
            f'rows = {contract["rows"]} : i64, cols = {contract["cols"]} : i64, '
            f'tracks = {group["T"]} : i64, turn_split = {group["split"]} : i64, '
            f'windows = [{windows}]' + '} : () -> ()\n}\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('contract', nargs='?', default='mesh_3x5_A3H_win')
    args = parser.parse_args()
    print(emit(contract_named(args.contract)), end='')
