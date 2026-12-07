# Regression-derived mapping screen v0

This exploratory screen maps the compiler's 30 established standalone
programs plus four named concurrent designs on candidate 4 and the ABI-safe
3x6 resource mix. It is a reproducible intermediate workload set, **not** a
product-approved or product-weighted requirements suite. The four concurrent
cases are generated abstract combinations, so they show resource pressure;
they do not establish pin-level protocol behavior or a customer use case.

Results in `product_screen_v0.json`:

| Fabric | Mapped | Resource failures | Routing failures |
|---|---:|---:|---:|
| Candidate 4, 3x5 | 33/34 | 1 | 0 |
| Generic 3x6 ABI mix | 34/34 | 0 | 0 |

Candidate 4's sole failure is `combo_srx37_spi1h8_stx37`: it needs six
timers and seven merged timer/counter resources, while candidate 4 has five.
The 3x6 mix maps it. All 30 standalone programs map on both fabrics,
including I3C's program configuration; that is compiler mapping evidence,
not a claim that I3C passes the chip-pin or gate-level protocol tests.

The 3x6 result is compiler-only. It does not resolve the candidate-4-native
RTL implementation, physical area, congestion, or signoff gap. The exact
candidate-4 PDK-mapped baseline and its limitations are archived at
`../../protocol-emulator/experiments/physical_repair/candidate4_mapped_baseline_20261203/`.

The script `product_screen_v0.py` uses the existing compiler environment.
On the current node it was run with the OSS CAD Suite glibc loader and the
temporary CIRCT/Z3 library paths used by the 3x6 ABI screen. The script writes
the JSON result next to itself. The exact compiler HEAD and hashes of the
dirty compiler inputs used for this run are recorded in
`product_screen_v0_inputs.json`; the run used HEAD `33e9e96` plus those
worktree edits. To promote this screen to product evidence,
replace or weight the four generated mixes using explicit product rates,
durations, host-service assumptions, and concurrency requirements.
