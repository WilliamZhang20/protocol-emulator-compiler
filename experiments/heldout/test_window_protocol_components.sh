#!/bin/sh
# Window-fabric protocol components; each has an independent digital peer.
set -eu
: "${RTL_ROOT:?Set RTL_ROOT to the window-switch ASIC checkout}"
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO=$(CDPATH= cd -- "$HERE/../.." && pwd)
SPATIAL_FRONTEND=${SPATIAL_FRONTEND:-"$REPO/target/debug/spatial"}
TEMP=$(mktemp -d)
trap 'rm -rf "$TEMP"' EXIT HUP INT TERM
for name in can_window sd_cmd0_window sd_4bit_logic_probe sd_4bit_interleaved sd_parallel_receive qi_biphase_tx cec_header_tx ble_advertising_sync; do
    python3 "$REPO/backend/build.py" mesh_3x5_A3H_win "$HERE/$name.spt" "$TEMP/$name" --frontend "$SPATIAL_FRONTEND"
    PYTHONPATH="$HERE:$REPO/backend${PYTHONPATH:+:$PYTHONPATH}" make -C "$RTL_ROOT/test" -f Makefile.mesh \
        MESH="$TEMP/$name" SIM="${SIM:-icarus}" SIM_BUILD="$TEMP/build-$name" \
        COCOTB_TEST_MODULES="${name}_test" COCOTB_RESULTS_FILE="$TEMP/results-$name.xml"
done
