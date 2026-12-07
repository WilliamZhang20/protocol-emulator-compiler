#!/bin/bash
#SBATCH --partition=compute
#SBATCH --cpus-per-task=8
#SBATCH --time=08:00:00
#SBATCH --job-name=c4-lg1tc-map
#SBATCH --output=/scratch/wzhang20/eda/candidate4_logic_to_tc_map_container.log
set -euo pipefail
export SPATIAL_FRONTEND=/scratch/wzhang20/eda/spatial-container
export SPATIAL_CIRCT_LIB=/scratch/wzhang20/eda/locality_20261202/libspatial_frontend.so
export CANDIDATE4_MAPPING_OUT=/scratch/wzhang20/eda/candidate4_logic_to_tc_cell1_mapping_detailed.json
export PYTHONPATH=/home/wzhang20/Documents/protocol-emulator-compiler/backend:/home/wzhang20/Documents/protocol-emulator-compiler/experiments/arch_study
export LD_LIBRARY_PATH=/scratch/wzhang20/eda/compiler_runtime_libs:/scratch/wzhang20/eda/circt/firtool-1.164.0/lib
cd /home/wzhang20/Documents/protocol-emulator-compiler/experiments/arch_study
apptainer exec --cleanenv \
  --bind /scratch --bind /home \
  --env SPATIAL_FRONTEND="$SPATIAL_FRONTEND" \
  --env SPATIAL_CIRCT_LIB="$SPATIAL_CIRCT_LIB" \
  --env CANDIDATE4_MAPPING_OUT="$CANDIDATE4_MAPPING_OUT" \
  --env PYTHONPATH="$PYTHONPATH" \
  --env LD_LIBRARY_PATH="$LD_LIBRARY_PATH" \
  /scratch/wzhang20/eda/librelane-3.1.0.dev3 \
  python3.13 map_candidate4_logic_to_tc.py
