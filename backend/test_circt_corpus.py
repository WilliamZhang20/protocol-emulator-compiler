#!/usr/bin/env python3
"""Check structured CIRCT source operations against the complete example corpus."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from lowering.circt_bridge import CirctBridgeError, load_source_ir

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = os.environ.get('SPATIAL_FRONTEND', str(ROOT / 'target/debug/spatial'))
TOOL = os.environ['CIRCT_MAP']


def main():
    examples = sorted(p for p in (ROOT / 'examples').rglob('*.spt')
                      if 'target' not in p.relative_to(ROOT / 'examples').parts)
    fixture = ROOT / 'backend/fixtures/source_ir_sha256.txt'
    expected = {name: digest for digest, name in (line.split('  ', 1) for line in fixture.read_text().splitlines())}
    names = {str(p.relative_to(ROOT)) for p in examples}
    missing, stale = sorted(names - set(expected)), sorted(set(expected) - names)
    assert not missing and not stale, (
        f'{fixture.relative_to(ROOT)} is out of step with examples/: '
        f'no digest for {missing}, digest for a removed example {stale}. Add a new example\'s '
        'line (sha256 of its verified items/protocols/connections) only after checking its IR.')
    mismatched = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'program.mlir'
        for source in examples:
            mlir = subprocess.check_output([FRONTEND, 'frontend-mlir', str(source), '--inline-helpers'], text=True)
            assert not any(attr in mlir for attr in ('item_json', 'event_json', 'protocol_json', 'input_json', 'stream_json'))
            path.write_text(mlir)
            verified = load_source_ir(os.environ['SPATIAL_CIRCT_LIB'], mlir)
            subset = {key: verified[key] for key in ('items', 'protocols', 'connections')}
            encoded = json.dumps(subset, sort_keys=True, separators=(',', ':')).encode()
            if hashlib.sha256(encoded).hexdigest() != expected[str(source.relative_to(ROOT))]:
                mismatched.append(str(source.relative_to(ROOT)))
    assert not mismatched, f'structured source IR changed for {len(mismatched)} examples: {mismatched}'
    if os.environ.get('SPATIAL_CIRCT_LIB'):
        try:
            load_source_ir(os.environ['SPATIAL_CIRCT_LIB'], 'module { invalid }')
        except CirctBridgeError:
            pass
        else:
            raise AssertionError('native bridge accepted invalid MLIR')
    print(f'PASS structured CIRCT source IR for {len(examples)} examples')


if __name__ == '__main__':
    main()
