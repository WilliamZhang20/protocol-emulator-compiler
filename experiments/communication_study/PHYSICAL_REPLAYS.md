# Window chip physical repair replays

Source: RTL bdd424dde7c6d70a184ca34e2ab159cef56c3ee0 and GitHub Actions GDS
run 46838147219. The archived CI run is staged at
`/scratch/wzhang20/eda/physical_bdd/runs/wokwi`; neither active working tree
was used as a source of RTL. The exact generated settings and Slurm scripts are
under `/scratch/wzhang20/eda/physical_bdd/src/config_{baseline,antenna,slew,clock}.json`
and `/scratch/wzhang20/eda/physical_bdd/{baseline,antenna,slew,clock}.sbatch`.

Each flow resumes from the archived baseline state and stops after post-route
STA. Baseline, antenna and slew resume after CTS; clock resumes before CTS.
The latter differences are essential: changing CTS clustering after the tree
is built cannot test it. Baseline replay is needed to identify differences
introduced by the local environment and restart point.

| Replay | Change relative to baseline | Intended measurement |
|---|---|---|
| baseline | none | Reproduce route and timing before judging differences |
| antenna | GRT and DRT antenna margins 30%; 3 DRT repair iterations | Post-route antenna, route DRC, area and all-corner timing |
| slew | post-GRT slew margin 50%, max wire 250 µm (baseline 25%, 400 µm) | Post-route slew, area, wirelength, timing and congestion |
| clock | CTS sink-cluster size 6 (baseline automatic) | Clock-leaf fanout, skew, hold, setup, congestion and area |

Stopping at post-route STA gives evidence about routed design and extracted
timing, but **does not establish GDS streamout, KLayout DRC, LVS or precheck**.
Any promising change requires those on a complete rerun. No repair has been
adopted in the RTL repository. Pending or failed Slurm jobs are not results.

Use `python3 physical_replay_summary.py RUN_DIR` on a completed replay. The
baseline report extractor is `physical_baseline.py`; the OpenROAD Tcl
`extract_congestion.tcl` saves the raw over-capacity global-route grid cells.

As of submission, baseline Slurm job 1470777 is running; antenna 1470778,
slew 1470779 and clock 1470780 are queued on the compute partition. Check
`squeue -j 1470777,1470778,1470779,1470780` and each replay's log before
interpreting its status. Jobs can expire or fail; a submitted job is not a
physical result.
