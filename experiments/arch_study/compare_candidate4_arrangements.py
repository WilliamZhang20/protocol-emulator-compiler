#!/usr/bin/env python3
"""Reproduce compiler/geometry screens for candidate-4 and Anneal0-LR maps.

Uses the archived lowered 1,000-combination corpus, so this does not need the
CIRCT frontend library. It is only a logical/region-centre screen; it does not
model detailed placement, congestion, timing, or signoff.
"""
import hashlib
import json
import subprocess
from pathlib import Path

from arrange import demand_weights, evaluate, physical

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "combo_designs3.json"
ARRANGEMENTS = HERE / "arrange_search_4sh5tc_crc6_20261202.json"
FULL_MAP = HERE / "arrange_map45_20261202.json"
SINGLE_MAP = HERE / "arrange_map45singles_crc6_20261202.json"
OUT = HERE / "candidate4_arrangement_geometry_screen.json"
ARRANGE_SOURCE = HERE / "arrange.py"


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    corpus = json.loads(CORPUS.read_text())
    candidates = json.loads(ARRANGEMENTS.read_text())
    weights = demand_weights(corpus)
    rows = {}
    maps = {}
    for i in (3, 4):
        name = f"crc6cand_{i}"
        kinds = candidates[i][0]
        maps[name] = kinds

    # Current physical P10 kind map, then six controlled Anneal0-LR
    # rebalances. Historical Anneal0-LR has 3 shifters/6 timers; swapping one
    # timer for one shifter matches P10's 4 shifters/5 timers without changing
    # total cells, IO/logic counts, or CRC placement relative to its linked PE.
    maps["p10_current"] = [
        "lg", "lg", "lg", "tc", "tc",
        "tc", "crc", "sh", "io", "sh",
        "sh", "io", "tc", "sh", "tc",
    ]
    anneal0_lr = [
        "io", "tc", "tc", "tc", "tc",
        "sh", "sh", "crc", "lg", "lg",
        "tc", "io", "sh", "tc", "lg",
    ]
    for cell in (1, 2, 3, 4, 10, 13):
        kinds = list(anneal0_lr)
        kinds[cell] = "sh"
        maps[f"anneal0_lr_tc{cell}_to_sh"] = kinds

    for name, kinds in maps.items():
        mapping = evaluate(kinds, name, corpus, weights)
        rows[name] = {
            "kinds": kinds,
            "proxy": mapping["proxy"],
            "mapped": mapping["mapped"],
            "programs": mapping["programs"],
            "failures": mapping["failures"],
            "mean_grid_steps_per_link": mapping["mean_grid"],
            "mean_window_distance": mapping["mean_window"],
            "physical_region_center_screen_by_orientation": physical(
                kinds, name, corpus
            ),
        }

    rows["deltas_candidate4_minus_alternate"] = {
        "mean_grid_steps_per_link": round(
            rows["crc6cand_4"]["mean_grid_steps_per_link"]
            - rows["crc6cand_3"]["mean_grid_steps_per_link"], 3
        ),
        "as_drawn_link_um": (
            rows["crc6cand_4"]["physical_region_center_screen_by_orientation"][0]["link_um"]
            - rows["crc6cand_3"]["physical_region_center_screen_by_orientation"][0]["link_um"]
        ),
        "best_orientation_link_um": (
            min(r["link_um"] for r in rows["crc6cand_4"]["physical_region_center_screen_by_orientation"].values())
            - min(r["link_um"] for r in rows["crc6cand_3"]["physical_region_center_screen_by_orientation"].values())
        ),
    }
    result = {
        "method": "compiler mapping plus fixed mesh-region-centre Manhattan-distance proxy",
        "limitations": [
            "1,000 cached generated combinations only; named standalone programs are not included in this run",
            "not a physical placement, congestion, timing, routing, or signoff result",
            "pad and stream locations are fixed approximations from the historical die geometry",
            "Anneal0-LR rebalances are a controlled compiler screen, not applied to RTL",
        ],
        "demand_weights": weights,
        "inputs_sha256": {
            str(p.name): sha256(p) for p in
            (CORPUS, ARRANGEMENTS, FULL_MAP, SINGLE_MAP, ARRANGE_SOURCE, Path(__file__))
        },
        "cross_reference": {
            "full_1030_map_file": FULL_MAP.name,
            "single_program_map_file": SINGLE_MAP.name,
        },
        "compiler_git_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE.parents[1], text=True
        ).strip(),
        "compiler_worktree_dirty": bool(subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=HERE.parents[1], text=True
        ).strip()),
        "rows": rows,
    }
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT}")
    for name in maps:
        row = rows[name]
        print(name, row["mapped"], "/", row["programs"], row["failures"],
              "grid", row["mean_grid_steps_per_link"],
              "geometry", row["physical_region_center_screen_by_orientation"])


if __name__ == "__main__":
    main()
