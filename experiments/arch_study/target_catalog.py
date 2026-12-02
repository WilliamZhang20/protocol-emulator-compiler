#!/usr/bin/env python3
"""Named hardware targets shared by the compiler and architecture studies.

The general contract, geometry and routing models live in fabric_arch; this
catalog specifies concrete chip revisions and experimental variants. Import
these functions directly in new code. fabric_arch retains compatibility
wrappers for existing studies and scripts.
"""
import copy

from hardware.architecture import make_contract, PAD_TO_SAMPLE


def test_mesh():
    """The test configuration (a 3 x 5 candidate: 3 rows, 5 columns, wide
    like the 8 x 4 Tiny Tapeout die). Not the chosen fabric: the grid-size
    study decides the size and mix. test_3x5c (step 4 L3): the bottom-centre
    timer of test_3x5b is a counter, and the shifter cells have contexts
    (an FSM whose mux has a constant-1 case must sit at the cell it drives,
    e.g. a shifter's start level). Contexts on io, shifter and crc cells."""
    k = ['timer', 'io', 'timer', 'io', 'timer',
         'shifter', 'crc', 'shifter', 'crc', 'shifter',
         'timer', 'io', 'counter', 'io', 'timer']
    return make_contract(3, 5, k, [4 if x in ('io', 'crc', 'shifter') else 1 for x in k], 6, 'test_3x5c')


def logic_meshes():
    """The chips with logic cells (FABRIC_REORG.md: a little programmable
    logic beside the coarse tiles; each branch's src/project.v is one):
    3 x 5 with four timers (Ethernet's link timing), and 3 x 4 where the
    small timers are LUTs. Contexts on io, shifter and crc cells; shifters
    on both sides of the word-port crc (the I2C machines route only so)."""
    T, I, S, C, K, L = 'timer', 'io', 'shifter', 'crc', 'counter', 'logic'

    def mesh(name, rows, cols, kinds, wp):
        return make_contract(rows, cols, kinds, [4 if k in (I, S, C) else 1 for k in kinds], wp, name)
    k35 = [T, L, I, L, T, S, C, S, C, I, T, K, L, K, T]
    out = [mesh('mesh_3x5_L3', 3, 5, k35, 6),
            mesh('mesh_3x4_L3', 3, 4, [T, L, I, L, S, C, S, I, T, K, L, K], 5),
            # The area-reduced 3 x 5 (FABRIC_REORG.md O3, single protocol):
            # contexts only on the four cells programs switch (io (0,2),
            # the word-port crc (1,1), shifter (1,2), io (1,4); the west
            # shifter and east crc never use a second context), and only
            # tracks 0 and 2 (one per turn class) held per context.
            make_contract(3, 5, k35, [4 if i in (2, 6, 7, 9) else 1 for i in range(15)], 6, 'mesh_3x5_L3S',
                          ctx_tracks=0b0101),
            # ACTOR_FABRIC.md A2: the same tiles, every switch static; the
            # logic cells also offer the control-actor mode, so a machine is
            # one actor (a logic cell) instead of switch contexts.
            make_contract(3, 5, k35, [1] * 15, 6, 'mesh_3x5_A2', actor=True),
            # ACTOR_FABRIC.md A3: A2 with the merged timer/counter PE (the
            # counter cells become timer cells: one pool of six).
            make_contract(3, 5, [T if k == K else k for k in k35], [1] * 15, 6, 'mesh_3x5_A3', actor=True,
                          merged_tc=True),
            # The physical baseline (the actor chip's first GDS): A3 with
            # the merged pool cut to five, the workload's peak (cell 0 is
            # switch-only: every program maps with any one of the six
            # removed).
            make_contract(3, 5, ['none'] + [T if k == K else k for k in k35][1:], [1] * 15, 6, 'mesh_3x5_A3B',
                          actor=True, merged_tc=True),
            # A3B with one switch per 2 x 2 group of cells (3 wires each way
            # between neighbouring groups, the turn rule split at track 1)
            # and the second CRC (cell 8, unused by every program) switch-only
            # (experiments/switch_study/README.md).
            make_contract(3, 5, ['none'] + [T if k == K else k for k in k35][1:8] + ['none'] +
                          [T if k == K else k for k in k35][9:], [1] * 15, 6, 'mesh_3x5_A3G',
                          actor=True, merged_tc=True, group={'w': 2, 'h': 2, 'T': 3, 'split': 1})]
    # A3G samples pins exactly at timer edges that drive pins
    # (fabric_lower.pin_exact_samples): a shifter's input follows its pad by
    # PAD_TO_SAMPLE clocks (experiments/heldout/README.md, the SPI trace).
    out[-1]['latency'] = dict(out[-1]['latency'], pad_to_sample=PAD_TO_SAMPLE)
    # A3G's host reads every shifter's one-byte holding register occupancy
    # and receive register (mesh_host 0x20-0x25, 0x30+c; RTL
    # experiment/held-status): extra elastic streams through them.
    out[-1]['host'] = {'held_status': True}
    # A3H: A3G with a shifter in cell 0 and a timer in cell 8, the two
    # resources the held-out combined protocols run out of first (RTL
    # experiment/blank-fill).
    out.append(_blank_fill(out[-1], 'mesh_3x5_A3H', 'shifter', 'timer'))
    # A3H with cells 4, 9 and 14 on one switch (the last column's two ragged
    # groups merged): arch_study/README.md variant col4, RTL
    # experiment/switch-col4 (mesh.v GMAP). Measured, not yet the chip.
    c4 = copy.deepcopy(out[-1])
    c4['name'] = 'mesh_3x5_A3H_col4'
    c4['layout']['group'] = dict(c4['layout']['group'], cells=[[0, 1, 5, 6], [2, 3, 7, 8], [4, 9, 14], [10, 11], [12, 13]])
    out.append(c4)
    # A3H with a second stream reader and writer (RTL experiment/bank-streams,
    # mesh.v STREAMS2): a second transmit stream and a second receive stream
    # run from and into SRAM without the host pacing them byte by byte
    # (arch_study/README.md section 3). Measured, not yet the chip.
    # A3H with a switch over every 2 x 2 window of cells (eight, overlapping:
    # an interior cell sits under four), two wires each way between windows
    # two columns apart: arch_study/README.md variant windows_T2, RTL
    # experiment/switch-windows (mesh.v GROUP=2). Measured, not yet the chip.
    wn = copy.deepcopy(out[-1])
    wn['name'] = 'mesh_3x5_A3H_win'
    wn['layout']['group'] = dict(wn['layout']['group'], T=2, overlap=True, cells=[
        [0, 1, 5, 6], [1, 2, 6, 7], [2, 3, 7, 8], [3, 4, 8, 9], [5, 6, 10, 11], [6, 7, 11, 12], [7, 8, 12, 13],
        [8, 9, 13, 14]])
    out.append(wn)
    s2 = copy.deepcopy(out[-3])
    s2['name'] = 'mesh_3x5_A3H_s2'
    s2['host'] = dict(s2['host'], streams2=True)
    out.append(s2)
    return out


def _blank_fill(a3g, name, at0, at8):
    """A3G with its switch-only cells 0 and 8 filled."""
    kinds = [c['kind'] for c in a3g['cells']]
    kinds[0], kinds[8] = at0, at8
    c = make_contract(3, 5, kinds, [1] * 15, 6, name, actor=True, merged_tc=True,
                      group={'w': 2, 'h': 2, 'T': 3, 'split': 1})
    c['latency'] = dict(c['latency'], pad_to_sample=PAD_TO_SAMPLE)
    c['host'] = dict(a3g.get('host', {}))
    # Registered actor outputs (mesh.v ACTOR=2): a selection arrives one clock
    # after its inputs, so no path crosses an actor combinationally and the
    # chip's static timing covers every route (RTL tools/sta/sweep.sh found
    # combinational actor chains up to 12.5 ns past the clock on A3H). The
    # lowering delays the paths that meet a selection to match
    # (fabric_lower.balance_latency).
    c['layout'] = dict(c['layout'], actor=dict(c['layout']['actor'], registered=True))
    return c


def blank_fill_meshes():
    """Candidates that fill A3G's switch-only cells 0 and 8 with the two
    resources the held-out combined-protocol matrix runs out of first (one
    shifter, one timer), in both orders: experiments/heldout/README.md, Family 3.
    A3H (shifter at 0, timer at 8) is also a chip (logic_meshes; RTL
    experiment/blank-fill); A3Hb is measured only."""
    a3g = next(c for c in logic_meshes() if c['name'] == 'mesh_3x5_A3G')
    return [_blank_fill(a3g, 'mesh_3x5_A3H', 'shifter', 'timer'), _blank_fill(a3g, 'mesh_3x5_A3Hb', 'timer', 'shifter')]
