#!/usr/bin/env python3
"""Check window mapping against the baseline verified during the CIRCT migration."""
import hashlib
import json
import os
from pathlib import Path
import sys

from build import build, contract_named
from lowering.frontend import LowerError
from mapping.router import MapError

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / 'backend/fixtures/window_mapping_sha256.txt'


def main():
    os.chdir(ROOT)
    expected = {} if '--record' in sys.argv else dict(
        line.split('  ', 1)[::-1] for line in FIXTURE.read_text().splitlines())
    results, changed = {}, []
    target = contract_named('mesh_3x5_A3H_win')
    for source in sorted(p for p in (ROOT / 'examples').rglob('*.spt')
                         if 'target' not in p.relative_to(ROOT / 'examples').parts):
        name = str(source.relative_to(ROOT))
        try:
            # relative to the root (the cwd, below): a failure's message
            # quotes the path, and build.py cuts it at 300 characters, so
            # an absolute path would make the baseline depend on the checkout
            bits, plan, interface, _ = build(target, source.relative_to(ROOT))
            result = ['ok', bits, plan, interface]
        except (LowerError, MapError) as error:
            result = ['error', error.cls, str(error)]
        encoded = json.dumps(result, sort_keys=True, separators=(',', ':')).encode()
        results[name] = hashlib.sha256(encoded).hexdigest()
        if expected and name in expected and results[name] != expected[name]:
            changed.append(name)
    if '--record' in sys.argv:
        FIXTURE.write_text(''.join(f'{digest}  {name}\n' for name, digest in results.items()))
    else:
        missing, stale = sorted(results.keys() - expected.keys()), sorted(expected.keys() - results.keys())
        assert not changed and not missing and not stale, (
            f'mapping changed for {changed}; no baseline for {missing}; baseline for a removed example '
            f'{stale} ({FIXTURE.relative_to(ROOT)}: --record rewrites it, only after checking the change)')
    print(f'PASS window mapping baseline for {len(results)} examples')


if __name__ == '__main__':
    main()
