# hub_study: PE arrangements scored by the compiler mapper (2026-12-08)

Corpus: the 29 fabric singles plus `arch_study/combos3` (1,000 two- and
three-protocol programs), 1,029 in all. Contract resources are edge-io
revision D's: 3 logic, 7 timers, 4 shifters, 1 CRC, 3 edge io units and
12 chip pins. Each program gets 60 placement tries.

`hub_map.py` (result `hub_map_20261208.json`):

| Arrangement (rows top to bottom) | Mapped | Link distance (cells, mean) | Used cell to CRC | Route hops (mean) | Wirelength |
|---|---|---|---|---|---|
| today: L L L T T / T C S T S / S T T S T | **686** | 1.041 | 1.738 | 0.248 | 9.03 |
| hub: L T S T L / T S C S T / T L S T T | 685 (usb lost) | 1.020 | 1.388 | 0.036 | 8.76 |
| hub_b: L T S T L / T S C S T / T T S L T | 685 (usb lost) | 1.013 | 1.346 | 0.047 | 8.75 |
| hub_row: T L S L T / S S C S T / T T T L T | **686** | 1.040 | 1.485 | 0.222 | 9.08 |

- Every failure in every arrangement is a resource count, 343 programs:
  timers 8 > 7, and shifters 5 or 6 > 4.
- `hub` and `hub_b` lose usb, which does not route at 1,500 tries either.
  That breaks the zero-loss rule.
- `hub_row` keeps all 686 and brings used cells closer to the CRC, 1.49
  against 1.74. Link distance and hops are unchanged, so it is no gain for
  the router. The physical gain has to come from placement: SRAMs and the
  word network under the centre.

## Zero-loss check of the switch fabrics (`fabric_graph/studies/corpus_loss.py`)

Every program that maps on the chip contract, rev D window fabric, is
routed on each switch fabric graph at the same placement. Result in
`corpus_loss_20261208.json`:

| Fabric | Routed |
|---|---|
| 8 switches (the chip's switch grid) | **686/686** |
| 15 switches, corners, 3/2/6 | 686/686 |
| 15 switches, corners, 3/2/8 | 686/686 |
| 15 switches, corners, 4/2/6 | 686/686 |

The 8-switch grid loses no program of the corpus. 15 switches add none,
because no failure in the corpus is a routing failure.

Run both in the librelane container: `run_hub.sbatch`, `run_loss.sbatch`.
The CIRCT bridge needs the container's glibc. The Rust frontend is the
host build, `target/debug/spatial`, with `/cvmfs` bound.
