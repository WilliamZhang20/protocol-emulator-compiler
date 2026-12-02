#!/bin/sh
# Build the source IR verifier independently of historical mapping experiments.
set -eu
: "${CIRCT_PREFIX:?Set CIRCT_PREFIX to a CIRCT installation}"
CXX=${CXX:-c++}
OUT=${OUT:-/tmp/spatial-ir-tool}
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
"$CXX" -std=c++17 -O1 -fno-rtti -I"$CIRCT_PREFIX/include" \
  "$HERE/dialect.cpp" "$HERE/frontend_tool.cpp" \
  -L"$CIRCT_PREFIX/lib" -Wl,--allow-shlib-undefined -Wl,-rpath,"$CIRCT_PREFIX/lib" \
  -lMLIRParser -lMLIRIR -lMLIRSupport -lLLVMCore -lLLVMSupport -o "$OUT"
LIB=${LIB:-"$(dirname -- "$OUT")/libspatial_frontend.so"}
"$CXX" -std=c++17 -O1 -fno-rtti -fPIC -shared -I"$CIRCT_PREFIX/include" \
  "$HERE/dialect.cpp" "$HERE/frontend_bridge.cpp" \
  -L"$CIRCT_PREFIX/lib" -Wl,--allow-shlib-undefined -Wl,-rpath,"$CIRCT_PREFIX/lib" \
  -lMLIRParser -lMLIRIR -lMLIRSupport -lLLVMCore -lLLVMSupport -o "$LIB"
printf 'Built %s and %s\n' "$OUT" "$LIB"
