#!/usr/bin/env python3
"""CIRCT must preserve helper-expanded source IR consumed by fabric lowering."""
import os
from pathlib import Path
import subprocess
import tempfile

from lowering.circt_bridge import CirctBridgeError, load_source_ir

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = os.environ.get('SPATIAL_FRONTEND', str(ROOT / 'target/debug/spatial'))
MAPPER = os.environ['CIRCT_MAP']
LIBRARY = os.environ['SPATIAL_CIRCT_LIB']


def main():
    with tempfile.TemporaryDirectory() as tmp:
        for name in ('spi', 'i2c', 'fabric/i2c_target', 'protocol_control', '../experiments/heldout/sd_parallel_receive'):
            source = ROOT / 'examples' / f'{name}.spt'
            path = Path(tmp) / f'{Path(name).name}.mlir'
            path.write_bytes(subprocess.check_output(
                [FRONTEND, 'frontend-mlir', str(source), '--inline-helpers']))
            mlir = path.read_text()
            assert 'item_json' not in mlir and 'event_json' not in mlir and 'protocols_json' not in mlir
            restored = load_source_ir(LIBRARY, mlir)
            assert restored['items'], name
            assert not any(i['kind'] == 'function' and not i.get('exported') for i in restored['items'])
            if name == 'fabric/i2c_target':
                text = path.read_text()
                assert '"spatial.machine"' in text
                machine_lines = [line for line in text.splitlines() if '"spatial.machine"' in line]
                assert all('item = ' not in line for line in machine_lines), 'machine duplicates the legacy item'
                assert 'to = "STARTED"' in text
                path.write_text(text.replace('to = "STARTED"', 'to = "NO_SUCH_STATE"', 1))
                invalid = subprocess.run([MAPPER, '--verify', str(path)], capture_output=True)
                assert invalid.returncode != 0, 'CIRCT accepted an invalid machine destination'
        # Mutating typed target-independent semantics must fail verification.
        parallel = Path(tmp) / 'sd_parallel_receive.mlir'
        text = parallel.read_text()
        assert '"spatial.parallel_receive"' in text
        parallel_line = next(line for line in text.splitlines() if '"spatial.parallel_receive"' in line)
        assert 'item = ' not in parallel_line, 'parallel receive duplicates the legacy item'
        for old, new in [('min_period = 60 : i64', 'min_period = 0 : i64'),
                         ('symbols = 8 : i64', 'symbols = 0 : i64'),
                         ('padding = 0 : i64', 'padding = 2 : i64'),
                         ('clock = "sd_clk"', 'clock = "missing"'),
                         ('inputs = ["dat0", "dat1", "dat2", "dat3"]',
                          'inputs = ["dat0", "dat0", "dat2", "dat3"]')]:
            assert old in text
            parallel.write_text(text.replace(old, new, 1))
            invalid = subprocess.run([MAPPER, '--verify', str(parallel)], capture_output=True)
            assert invalid.returncode != 0, f'CIRCT accepted invalid parallel receive: {new}'
        # Pin direction and resolution are checked across declarations.
        bad_source = Path(tmp) / 'bad-pin.spt'
        original = (ROOT / 'experiments/heldout/sd_parallel_receive.spt').read_text()
        for bad in (original.replace('pin dat3: in', 'pin dat3: out = 1'),
                    original.replace('pin dat3: in', 'pin other: in')):
            bad_source.write_text(bad)
            parallel.write_bytes(subprocess.check_output([FRONTEND, 'frontend-mlir', str(bad_source)]))
            invalid = subprocess.run([MAPPER, '--verify', str(parallel)], capture_output=True)
            assert invalid.returncode != 0, 'CIRCT accepted an undeclared or output-only input pin'
        # Logical analysis belongs to CIRCT, and source states are not
        # restricted by the old 256-state experimental tile limit.
        wide = Path(tmp) / 'wide.spt'
        wide.write_text('protocol p on input { transition 0 high -> 300 action 4 }')
        parallel.write_bytes(subprocess.check_output([FRONTEND, 'frontend-mlir', str(wide)]))
        report = load_source_ir(LIBRARY, parallel.read_text())
        graph = report['protocols'][0]
        assert graph['states'] == 301 and graph['analysis']['reachable_states'] == [0, 300]
        assert graph['analysis']['unreachable_state_count'] == 299
        # Stream references are derived from declarations in CIRCT, including
        # ambiguity and unresolved names, rather than copied from Rust's graph.
        wide.write_text('clock 50 MHz\npin input: in\npin input: in\n'
                        'export stream data: input.rise -> missing.out\n')
        text = subprocess.check_output([FRONTEND, 'frontend-mlir', str(wide)], text=True)
        assert '"spatial.frontend_stream"' not in text
        stream = load_source_ir(LIBRARY, text)['connections']['streams'][0]
        assert stream['source_references'] == [dict(name='input', output='rise',
                                                   resolution='ambiguous', signal_kind='unknown')]
        assert stream['destination_references'] == [dict(name='missing', output='out',
                                                        resolution='unresolved', signal_kind='unknown')]
        # CIRCT expands nested private helpers, preserves substitution, and
        # rejects invalid calls with the language diagnostic.
        wide.write_text('fn inner(x: bit) { wait x }\n'
                        'fn outer(y: bit) { inner(y) }\n'
                        'export fn run() { outer(signal) }\n')
        raw = subprocess.check_output([FRONTEND, 'frontend-mlir', str(wide)], text=True)
        assert len([i for i in load_source_ir(LIBRARY, raw)['items'] if i['kind'] == 'function']) == 3
        expanded = subprocess.check_output([FRONTEND, 'frontend-mlir', str(wide), '--inline-helpers'], text=True)
        functions = [i for i in load_source_ir(LIBRARY, expanded)['items'] if i['kind'] == 'function']
        assert len(functions) == 1 and functions[0]['body'][0]['signal']['name'] == 'signal'
        for program, message in [
                ('fn f(x: bit) { wait x }\nexport fn run() { f() }\n', 'missing arguments'),
                ('fn f(x: bit) { wait x }\nexport fn run() { f(wrong: 1) }\n', 'unknown argument'),
                ('fn f(x: bit) { wait x }\nexport fn run() { f(1, x: 1) }\n', 'duplicate argument'),
                ('fn f() { f() }\nexport fn run() { f() }\n', 'recursion')]:
            wide.write_text(program)
            text = subprocess.check_output([FRONTEND, 'frontend-mlir', str(wide), '--inline-helpers'], text=True)
            try:
                load_source_ir(LIBRARY, text)
            except CirctBridgeError as error:
                assert message in str(error), (message, error)
            else:
                raise AssertionError(f'CIRCT accepted invalid helper: {message}')
        # The production source-IR tool must not silently accept operations
        # belonging to the historical, non-window chip mapper.
        legacy = Path(tmp) / 'legacy.mlir'
        legacy.write_text('module { "spatial.fabric"() : () -> () }\n')
        rejected = subprocess.run([MAPPER, '--verify', str(legacy)], capture_output=True)
        assert rejected.returncode != 0, 'source IR tool accepted a legacy fabric operation'
    print('PASS CIRCT frontend round-trip and invalid machine rejection (SPI, I2C and I2C target)')


if __name__ == '__main__':
    main()
