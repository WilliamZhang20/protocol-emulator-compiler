"""Chip pins for a lowered design (edge contracts, edge_targets.py).

A contract's 'chip_pins' bonds 'bidir' bidirectional pads (0 ..) and 'split'
split pads (4 ..): each an input pin and a separate push-pull output pin
sharing one pad number, available in the host link's nibble mode
(RTL src/host_interface.v CTRL[3]).

A design whose pins fit the bidirectional pads keeps the plan's numbering
and runs with the full host link: programs that fit today's chip run as
they do today. Otherwise pins are assigned by direction: a pin both read
and driven, or driven open drain or with a switched enable, takes a
bidirectional pad; an input-only pin takes a split pad's input side and
an always-driven push-pull output-only pin its output side, overflowing
to the bidirectional pads. SPATIAL_FORCE_SPLIT=1 assigns every program by
direction (pin tests of nibble mode with programs that would fit the
bidirectional pads).
"""
import os


class PinError(Exception):
    cls = 'pins'


def assign_pins(design, plan_pins, pins):
    """Sets design['pins'] (and design['split_pads']); returns whether the
    program needs the nibble-mode host link. Raises PinError."""
    nb, ns = pins['bidir'], pins.get('split', 0)
    force = ns and os.environ.get('SPATIAL_FORCE_SPLIT') == '1'    # tests: nibble mode for any program
    if not force and all(v < nb for v in plan_pins.values()) and len(set(plan_pins.values())) == len(plan_pins):
        design['pins'] = {p: plan_pins[p] for p in design['pins']}
        return False
    ev = design.get('events', {}).values()
    read = {e['pin'] for e in ev if 'pin' in e} | {e['when']['pin'] for e in ev if e.get('when')}
    # A split pad's output (uo[k]) is always driven: a pin whose driver is
    # open drain or has a switched enable (released, tri-stated) needs a
    # bidirectional pad.
    con = design.get('connect', {})
    drv = {v['pin']: bool(v.get('push_pull')) and con.get(f'{d}.enable', 1) == 1
           for d, v in design.get('drivers', {}).items()}
    used = [p for p in plan_pins if p in read or p in drv]
    bidir = [p for p in used if (p in read and p in drv) or (p in drv and not drv[p])]
    ins = [p for p in used if p in read and p not in drv]
    outs = [p for p in used if p in drv and p not in read]
    split = list(range(nb, nb + ns))
    pads = {p: split[i] for i, p in enumerate(ins[:ns])}
    pads.update({p: split[i] for i, p in enumerate(outs[:ns])})
    over = bidir + ins[ns:] + outs[ns:]
    if len(over) > nb:
        raise PinError(f'pins: {len(over)} pins need the {nb} bidirectional pads ({len(bidir)} bidirectional, '
                       f'{len(ins)} in, {len(outs)} out, {ns} split pads)')
    pads.update({p: i for i, p in enumerate(over)})
    design['pins'] = {p: pads[p] for p in design['pins'] if p in pads}
    design['split_pads'] = split
    return True


def remap_plan(plan, design):
    """The test plan after assignment: its pin map, every {'pin': n} (peers,
    invariants) and every wire [a, b] move to the assigned pads. Pins the
    design never uses keep a free bidirectional pad if one is left. In the
    plan a split pad's two sides are separate pins: k (its input, ui[k])
    and k + 4 (its output, uo[k]), so a peer never confuses the pin it
    drives with the chip's output that shares the pad number."""
    split = set(design.get('split_pads', ()))
    driven = {v['pin'] for v in design.get('drivers', {}).values()}
    pins = {p: v + 4 if v in split and p in driven else v for p, v in design['pins'].items()}
    free = [i for i in range(4) if i not in pins.values()]
    for p in plan['pins']:
        if p not in pins and free:
            pins[p] = free.pop(0)
    old = {plan['pins'][p]: pins[p] for p in pins}

    def walk(x):
        if isinstance(x, dict):
            return {k: (old.get(v, v) if k == 'pin' and isinstance(v, int) else
                        [[old.get(a, a), old.get(b, b)] for a, b in v] if k == 'wires' else walk(v))
                    for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x
    out = walk({k: v for k, v in plan.items() if k != 'pins'})
    out['pins'] = pins
    return out
