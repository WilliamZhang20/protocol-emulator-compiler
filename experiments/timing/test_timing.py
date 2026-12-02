"""Focused mapped-path and rejection checks for the experimental timing IR."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import build
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arch_study"))
from target_catalog import logic_meshes
def contract_named(name):
    return next(c for c in logic_meshes() if c["name"] == name)
from fabric_timing import TimingError, analyze

ROOT = Path(__file__).resolve().parents[2]


class TimingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = contract_named('mesh_3x5_A3H')
        cls.spec = json.loads((ROOT / 'experiments/timing/i2c_ack.json').read_text())
        _, _, _, cls.result = build(cls.contract, ROOT / 'examples/fabric/i2c_target.spt')

    def test_mapped_path(self):
        report = analyze(self.contract, self.result, self.spec)
        self.assertEqual(report['response_sampling_edges'], 5)
        self.assertTrue(report['meets_deadline'])
        self.assertEqual(len(report['routes']), 2)
        self.assertEqual(report['actor_cell'], self.result['binding']['i2c_target/_ctl1'])

    def test_deadline_fails(self):
        spec = dict(self.spec, deadline_clocks=4)
        self.assertFalse(analyze(self.contract, self.result, spec)['meets_deadline'])

    def test_wrong_edge_and_state_fail_closed(self):
        for spec in (dict(self.spec, edge='rise'), dict(self.spec, to_state='WAIT')):
            with self.assertRaises(TimingError):
                analyze(self.contract, self.result, spec)

    def test_disconnected_route_fails_closed(self):
        result = dict(self.result, routed=copy.deepcopy(self.result['routed']))
        result['routed']['trees']['i2c_target/scl_fall'] = []
        with self.assertRaises(TimingError):
            analyze(self.contract, result, self.spec)


if __name__ == '__main__': unittest.main()
