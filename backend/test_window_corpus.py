#!/usr/bin/env python3
"""Check window mapping against the baseline verified during the CIRCT migration."""
import hashlib
import json
from pathlib import Path
import sys

from build import build, contract_named
from lowering.frontend import LowerError
from mapping.router import MapError

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / 'backend/fixtures/window_mapping_sha256.txt'


def main():
    expected = {} if '--record' in sys.argv else dict(
        line.split('  ', 1)[::-1] for line in FIXTURE.read_text().splitlines())
    results = {}
    target = contract_named('mesh_3x5_A3H_win')
    for source in sorted(p for p in (ROOT / 'examples').rglob('*.spt')
                         if 'target' not in p.relative_to(ROOT / 'examples').parts):
        name = str(source.relative_to(ROOT))
        try:
            bits, plan, interface, _ = build(target, source)
            result = ['ok', bits, plan, interface]
        except (LowerError, MapError) as error:
            result = ['error', error.cls, str(error)]
        encoded = json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
        results[name] = hashlib.sha256(encoded).hexdigest()
        if expected:
            assert results[name] == expected.get(name), f'{name}: mapping changed'
    if '--record' in sys.argv:
        FIXTURE.write_text(''.join(f'{digest}  {name}\n' for name, digest in results.items()))
    else:
        assert expected.keys() == results.keys(), 'mapping corpus changed'
    print(f'PASS window mapping baseline for {len(results)} examples')


if __name__ == '__main__':
    main()
