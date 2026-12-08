#!/bin/sh
# Run a command with the CIRCT frontend on a host whose glibc is older than
# the CIRCT release needs (firtool-1.164.0 wants GLIBC_2.38): inside an
# Ubuntu 24.04 container, the OS CI uses (.github/workflows/check.yaml).
#
# One-time setup (apptainer; no root needed with --fakeroot):
#   apptainer pull ubuntu2404.sif docker://ubuntu:24.04
#   apptainer build --fakeroot circt-env.sif tools/circt_container/circt-env.def
#   (circt-env.def bootstraps from ./ubuntu2404.sif: run the build next to it)
#   fetch CI's release and check its sha256 (the same as check.yaml):
#     curl -fsSL https://github.com/llvm/circt/releases/download/firtool-1.164.0/circt-full-shared-linux-x64.tar.gz
#     8bc16060f8a2d6af249b37b3f68705a4acc5a448f5776a28b6d97f13577e074e
#   tools/circt_container/run.sh sh -c 'CIRCT_PREFIX=$CIRCT_PREFIX OUT=$CIRCT_FRONTEND/spatial-ir-tool backend/circt/build.sh'
#
# Then, from the repository root, e.g.:
#   tools/circt_container/run.sh python3 backend/test_circt_corpus.py
#   tools/circt_container/run.sh sh -c 'cd backend && python3 build.py mesh_3x5_edgeio_d ../examples/usb.spt /tmp/usb'
#
# Settings (environment): CIRCT_IMAGE (the .sif), CIRCT_PREFIX (the
# extracted firtool-1.164.0), CIRCT_FRONTEND (where build.sh writes the
# tool and libspatial_frontend.so), CIRCT_BIND (extra apptainer -B paths: a
# host-built target/debug/spatial needs its dynamic loader's tree, e.g.
# /cvmfs on Compute Canada).
set -eu
: "${CIRCT_IMAGE:=/scratch/$USER/eda/containers/circt-env.sif}"
: "${CIRCT_PREFIX:=/scratch/$USER/eda/circt/firtool-1.164.0}"
: "${CIRCT_FRONTEND:=/scratch/$USER/eda/circt/frontend}"
: "${CIRCT_BIND:=/cvmfs}"
binds="-B $(pwd) -B $CIRCT_PREFIX -B $(dirname "$CIRCT_FRONTEND")"
for b in $CIRCT_BIND; do [ -e "$b" ] && binds="$binds -B $b"; done
mkdir -p "$CIRCT_FRONTEND"
exec apptainer exec $binds --pwd "$(pwd)" \
  --env LD_LIBRARY_PATH="$CIRCT_PREFIX/lib" \
  --env CIRCT_PREFIX="$CIRCT_PREFIX" --env CIRCT_FRONTEND="$CIRCT_FRONTEND" \
  --env CIRCT_MAP="$CIRCT_FRONTEND/spatial-ir-tool" \
  --env SPATIAL_CIRCT_LIB="$CIRCT_FRONTEND/libspatial_frontend.so" \
  --env PYTHONHASHSEED=0 \
  "$CIRCT_IMAGE" "$@"
