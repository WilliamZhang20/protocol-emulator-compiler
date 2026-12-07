#!/usr/bin/env python3
"""Capacity-only resource-mix sweep from the frozen 1,030-program census.

The 3x6 fabric has 18 PE slots, one reserved for CRC, leaving at most 17
programmable shifter/timer/IO/logic slots. Counts are upper bounds: this does
not model PE placement, ABI encodability, routing, functionality, or PPA.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = HERE / "resource_scenario_results.json"
out = HERE / "resource_mix_trade_results.json"
demands = json.loads(src.read_text())["program_demands"]
axes = ("sh", "tc", "io", "logic")


def count(profile):
    return sum(all(demand[a] <= profile[a] for a in axes)
               for demand in demands.values())

profiles = {
    "candidate4_3x5": {"sh": 4, "tc": 5, "io": 2, "logic": 3},
    "3x6_17_current": {"sh": 4, "tc": 7, "io": 2, "logic": 3},
    "3x6_18_current": {"sh": 4, "tc": 7, "io": 3, "logic": 3},
    "3x6_18_trade_logic_for_shifter": {"sh": 5, "tc": 7, "io": 3, "logic": 2},
    "3x6_18_trade_io_for_shifter": {"sh": 5, "tc": 7, "io": 2, "logic": 3},
    "3x6_18_trade_timer_for_shifter": {"sh": 5, "tc": 6, "io": 3, "logic": 3},
    "hypothetical_3x6_plus_one_shifter_19PE": {"sh": 5, "tc": 7, "io": 3, "logic": 3},
    "hypothetical_3x6_plus_two_generic_PEs_21PE": {"sh": 6, "tc": 7, "io": 3, "logic": 4},
}
rows = {}
for name, profile in profiles.items():
    total = sum(profile.values())
    rows[name] = {
        "generic_resource_slots": total,
        "crc_reserved_slots": 1,
        "total_pe_slots": total + 1,
        "fits_current_18_pe_fabric": total + 1 <= 18,
        "mapped_capacity_upper_bound": count(profile),
        "unmapped_capacity_count": len(demands) - count(profile),
        "profile": profile,
    }

# Candidate-4-nearby demand-only screens. The +1 profiles require a six-column
# topology or other extra PE slot; they are not physical implementations.
candidate4 = profiles["candidate4_3x5"]
candidate4_one_addition = {}
for axis in axes:
    profile = candidate4.copy()
    profile[axis] += 1
    candidate4_one_addition[axis] = {
        "profile": profile,
        "generic_resource_slots": sum(profile.values()),
        "total_pe_slots": sum(profile.values()) + 1,
        "mapped_capacity_upper_bound": count(profile),
    }

candidate4_one_for_one = {}
for removed in axes:
    for added in axes:
        if removed == added:
            continue
        profile = candidate4.copy()
        profile[removed] -= 1
        profile[added] += 1
        candidate4_one_for_one[f"{removed}_to_{added}"] = {
            "profile": profile,
            "generic_resource_slots": sum(profile.values()),
            "total_pe_slots": sum(profile.values()) + 1,
            "mapped_capacity_upper_bound": count(profile),
        }

best_by_slots = {}
for sh in range(7):
    for tc in range(8):
        for io in range(4):
            for logic in range(5):
                slots = sh + tc + io + logic
                if slots > 17:
                    continue
                mapped = count(dict(zip(axes, (sh, tc, io, logic))))
                old = best_by_slots.get(str(slots))
                row = {"profile": dict(zip(axes, (sh, tc, io, logic))),
                       "mapped_capacity_upper_bound": mapped}
                if old is None or mapped > old["mapped_capacity_upper_bound"]:
                    best_by_slots[str(slots)] = row
                elif mapped == old["mapped_capacity_upper_bound"]:
                    old.setdefault("tied_profiles", []).append(row["profile"])

result = {
    "source": "resource_scenario_results.json",
    "program_count": len(demands),
    "method": "independent per-program axis-capacity check; no placement/routing/ABI/functionality/PPA",
    "fabric_constraint": "18 PE slots, one reserved for CRC, at most 17 generic resource slots",
    "profiles": rows,
    "candidate4_plus_one_resource_capacity_only": candidate4_one_addition,
    "candidate4_one_for_one_resource_swaps_capacity_only": candidate4_one_for_one,
    "best_capacity_only_profile_by_generic_slot_budget": best_by_slots,
}
out.write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps({name: (row["total_pe_slots"], row["mapped_capacity_upper_bound"], row["unmapped_capacity_count"])
                  for name, row in rows.items()}, indent=2))
print("wrote", out)
