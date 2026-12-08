# fabric_graph studies

## length_mix.py: horizontal segment length mix (2026-12-08)

The variants keep 3 tracks per direction and change how many switches a
track spans. A length-2 track skips the switch in between: it cannot be
tapped or turned there. All variants are routed with `route.py` (PathFinder)
over the 82 compiled switch-grid programs, at today's placement.

Delays come from `tools/sta/edges.sh` on a local synthesis of 0c959ec, slow
corner, **without parasitics**. A length-2 hop is estimated as 1.5x a
length-1 hop.

| Mix (slot spans) | Routes | Max mux depth (mean) | Est. worst connection | Widest switch mux |
|---|---|---|---|---|
| 1,1,1 (chip) | **82/82** | 5 (1.82) | 4.90 ns (usb) | 24 |
| 1,1,2 | 81/82 (usb nibble) | 4 (1.77) | 4.35 ns (usb_device) | 23 |
| 1,2,2 | 81/82 (usb nibble) | 4 (1.77) | 4.26 ns (i2c_target_rw) | 23 |
| 2,2,2 | 80/82 (usb, usb nibble) | 4 (1.75) | 4.26 ns (i2c_target_rw) | 24 |

**Reading:**
- Length-2 segments cut the deepest route by one mux and the estimated
  worst connection by about 0.6 ns.
- Each length-2 slot costs usb routability at today's placement, because a
  skipped switch is a lost tap. usb is the program the user made a hard
  requirement.
- On today's workload, keep all length 1. Revisit together with the
  15-switch tiling, or if programs need longer routes. Two variants to try
  then:
  - length-2 tracks *in addition to* the 3 length-1 tracks;
  - mid-segment taps.

Run: `python3 -m fabric_graph.studies.length_mix RTL_REPO DELAYS.json`.
