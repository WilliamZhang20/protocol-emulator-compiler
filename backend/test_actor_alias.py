#!/usr/bin/env python3
"""Actor-register aliases must survive direct lowering, without LUT fallback."""
import copy
import tempfile
from pathlib import Path

from build import FRONTEND, contract_named, model_ir, plan
from hardware.architecture import config_bits, verilog_params
from lowering.frontend import lower
from mapping.router import Netlist, compile_designs

ROOT = Path(__file__).resolve().parent.parent


def lower_direct(source, contract):
    return lower(model_ir(FRONTEND, source), source.stem, plan(FRONTEND, source)['pins'],
                 contract, static_control=True)


def main():
    original = ROOT / 'examples/spi.spt'
    for name in ('mesh_3x5_A3H_win',):
        contract = contract_named(name)
        params = verilog_params(contract)
        assert params['CFG_BITS'] == config_bits(contract)
        assert int(params['GCELLS'].split("'d")[1]) == int('ed98dc87cb76ba659843873276216510', 16)
        design = lower_direct(original, contract)
        open_actor = next(k for k, v in design['tiles'].items() if v.get('machine') == 'open_fsm')
        assert design['connect']['bits.start'].startswith(open_actor + '.q')
        compile_designs(contract, [design])  # no fabric_build fallback
    # An actor reading the register as a transition event formerly left the
    # bare name in a *newly generated* actor input after the alias pass ran.
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'spi_extra.spt'
        source.write_text(original.read_text() + '''
          pin monitor: out = tracker.ON
          machine tracker {
              state OFF { on open -> ON }
              state ON { on finish -> OFF }
          }
        ''')
        contract = copy.deepcopy(contract_named('mesh_3x5_A3H_win'))
        # The extra machine and delay need four logic cells. This modified
        # contract tests compiler correctness, not fit on the current chip.
        contract['cells'][14]['kind'] = 'logic'
        design = lower_direct(source, contract)
        open_actor = next(k for k, v in design['tiles'].items() if v.get('machine') == 'open_fsm')
        tracker = next(k for k, v in design['tiles'].items() if v.get('machine') == 'tracker')
        inputs = [v for k, v in design['connect'].items() if k.startswith(tracker + '.s')]
        assert any(v.startswith(open_actor + '.q') for v in inputs), inputs
        Netlist([design])
        compile_designs(contract, [design])
    print('PASS direct actor-register lowering: shifter input, pad, and machine transition')


if __name__ == '__main__':
    main()
