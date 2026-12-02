#!/usr/bin/env python3
"""Default compiler input must not silently fall back to the legacy IR."""
import os
from pathlib import Path
from unittest.mock import patch
from build import FRONTEND
from lowering.frontend import LowerError, model_ir

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / 'examples/uart.spt'


def main():
    with patch.dict(os.environ, {'SPATIAL_CIRCT_LIB': '/definitely/missing/libspatial_frontend.so'}, clear=False):
        try:
            model_ir(FRONTEND, SOURCE)
        except LowerError as error:
            assert error.cls == 'compiler' and 'CIRCT' in str(error), str(error)
        else:
            raise AssertionError('missing CIRCT library silently fell back')
    print('PASS CIRCT is required')


if __name__ == '__main__': main()
