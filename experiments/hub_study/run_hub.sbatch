#!/bin/bash
#SBATCH --job-name=hub-map
#SBATCH --partition=compute
#SBATCH --time=04:00:00
#SBATCH --nodes=1
#SBATCH --output=/scratch/wzhang20/eda/hub_study/hub_%j.log
# The mapper over the 1,029-program corpus for each arrangement (hub_map.py),
# inside the librelane container (the CIRCT bridge needs its glibc); the
# Rust frontend is the host build (target/debug/spatial, /cvmfs bound).
C=/home/wzhang20/Documents/protocol-emulator-compiler
apptainer exec --cleanenv --bind /home --bind /scratch --bind /tmp --bind /cvmfs --pwd $C \
  --env PYTHONPATH=$C/backend:$C/experiments/arch_study \
  --env SPATIAL_CIRCT_LIB=/scratch/wzhang20/eda/locality_20261202/libspatial_frontend.so \
  --env LD_LIBRARY_PATH=/scratch/wzhang20/eda/compiler_runtime_libs:/scratch/wzhang20/eda/circt/firtool-1.164.0/lib \
  /scratch/wzhang20/eda/librelane-3.1.0.dev3 \
  python3 $C/experiments/hub_study/hub_map.py /scratch/wzhang20/eda/hub_study/hub_map.json \
    --combos $C/experiments/arch_study/combos3 --jobs 180 --tries 60
