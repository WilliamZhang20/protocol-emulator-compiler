#!/usr/bin/env python3
"""Single-program window-fabric mapping census; candidate 2-pair model is not RTL."""
import argparse
from collections import Counter
import copy
import json
from pathlib import Path
import sys

p = argparse.ArgumentParser()
p.add_argument('--repo', type=Path, required=True, help='isolated compiler checkout')
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
root = a.repo.resolve()
sys.path.insert(0, str(root / 'backend'))
from build import build, contract_named
from lowering.frontend import LowerError
from mapping.router import MapError

programs = {
    'uart': 'examples/uart.spt', 'spi_controller': 'examples/spi.spt',
    'spi_target': 'examples/spi_target.spt', 'i2c_target': 'examples/fabric/i2c_target.spt',
    'i2c_target_rw': 'examples/i2c_target_rw.spt', 'jtag': 'examples/jtag.spt',
    'swd': 'examples/swd.spt', 'ps2_host': 'examples/ps2_host.spt',
    'usb_device_rx': 'examples/usb_device_rx.spt', 'usb_device': 'examples/usb_device.spt',
    'ethernet_tx_coded': 'examples/ethernet_tx_coded.spt', 'ethernet_rx': 'examples/ethernet_rx.spt',
    'sd_bounded_capture': 'experiments/heldout/sd_parallel_receive.spt',
    'hdmi_cec_header_tx': 'experiments/heldout/cec_header_tx.spt',
    'qi_biphase_tx': 'experiments/heldout/qi_biphase_tx.spt',
    'can_window': 'experiments/heldout/can_window.spt',
    'synthetic_2rx_1tx': 'experiments/arch_study/programs/streams_rx2.spt',
    'synthetic_1rx_2tx': 'experiments/arch_study/programs/streams_tx2.spt',
}
base = contract_named('mesh_3x5_A3H_win')
variants = {'one_shared_pair': base, 'two_shared_pairs_model': copy.deepcopy(base)}
variants['two_shared_pairs_model']['host']['streams2'] = True
variants['two_shared_pairs_model']['name'] = 'hypothetical_window_two_pairs'

rows = []
for name, filename in programs.items():
    for variant, contract in variants.items():
        row = dict(program=name, source=filename, variant=variant, evidence='compiler architecture model only')
        try:
            _, _, interface, mapping = build(contract, root / filename)
            cells = sorted(set(mapping['binding'].values()))
            kinds = Counter(contract['cells'][i]['kind'] for i in cells)
            nets = Counter(c['sig'] for c in mapping['netlist'].consumers
                           if mapping['netlist'].signals[c['sig']]['type'] != 'const')
            functions = interface.get('functions', {})
            row.update(status='mapped', cells=cells, pe_counts=dict(sorted(kinds.items())),
                       tracks=mapping['tracks_used'], max_hops=mapping['max_hops'],
                       bit_nets=len(nets), bit_sink_edges=sum(nets.values()),
                       max_bit_fanout=max(nets.values(), default=0),
                       top_fanouts=sorted(nets.items(), key=lambda pair: (-pair[1], pair[0]))[:3],
                       declared_streams=interface.get('streams', {}),
                       functions={k: {'args': v.get('args'), 'returns': v.get('returns')}
                                  for k, v in functions.items()},
                       word_routes=mapping['netlist'].words)
        except (LowerError, MapError) as exc:
            row.update(status='refused', classification=exc.cls, reason=str(exc))
        rows.append(row)
        print(name, variant, row['status'], flush=True)
a.output.write_text(json.dumps(rows, indent=2, sort_keys=True) + '\n')
