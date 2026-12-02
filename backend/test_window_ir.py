#!/usr/bin/env python3
"""Check that the CIRCT window topology verifier accepts the actual contract."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('window_ir', HERE / 'circt/window_ir.py')
window_ir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(window_ir)


def main():
    mapper = os.environ['CIRCT_MAP']
    contract = window_ir.contract_named('mesh_3x5_A3H_win')
    text = window_ir.emit(contract)
    assert contract['rows'] == 3 and contract['cols'] == 5
    assert len(contract['layout']['group']['cells']) == 8
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'window.mlir'
        def verify(value, expected):
            path.write_text(value)
            result = subprocess.run([mapper, '--verify', str(path)], capture_output=True, text=True)
            assert (result.returncode == 0) == expected, result.stderr
        verify(text, True)
        verify(text.replace('0 : i64, 1 : i64, 5 : i64, 6 : i64',
                            '99 : i64, 1 : i64, 5 : i64, 6 : i64', 1), False)
        verify(text.replace('0 : i64, 1 : i64, 5 : i64, 6 : i64',
                            '1 : i64, 1 : i64, 5 : i64, 6 : i64', 1), False)
        verify(text.replace('turn_split = 1 : i64', 'turn_split = 99 : i64'), False)
    print('PASS window topology IR: real contract, invalid indices, duplicates and track split')


if __name__ == '__main__':
    main()
