"""Software-versus-RTL bit-exact equivalence (requires a Verilog simulator).

Each case runs the full feature scenario (item-memory read-back, inference,
both on-device learning modes, saturation, model read-back, restore, reset,
re-seeding) on the RTL and on the software emulator and demands identical
transcripts: every result beat and every register read.
"""
from __future__ import annotations

import pytest

from p34hdc.hdc import rtl_sim, scenarios
from p34hdc.hdc.core import HDCConfig

pytestmark = pytest.mark.skipif(rtl_sim.find_simulator() is None,
                                reason="no Verilog simulator: " + rtl_sim.simulator_description())

WORK = rtl_sim.PROJECT_ROOT / "build" / "rtl_sim"

# (name, config, windows per phase, model words read back, back-pressure)
CASES = [
    ("d1000",      HDCConfig(D=1000,  n_feat=5,  n_frames=3, n_class=2), 8, None, False),
    ("d2000",      HDCConfig(D=2000,  n_feat=8,  n_frames=4, n_class=2), 6, 12,   False),
    ("d4000",      HDCConfig(D=4000,  n_feat=8,  n_frames=4, n_class=2), 4, 8,    False),
    ("d6000",      HDCConfig(D=6000,  n_feat=8,  n_frames=4, n_class=2), 3, 6,    False),
    ("d8000",      HDCConfig(D=8000,  n_feat=8,  n_frames=4, n_class=2), 3, 6,    False),
    ("d10000",     HDCConfig(D=10000, n_feat=8,  n_frames=4, n_class=2), 3, 6,    False),
    ("backpress",  HDCConfig(D=1000,  n_feat=8,  n_frames=4, n_class=2), 8, 10,   True),
    ("saturate3",  HDCConfig(D=1000,  n_feat=5,  n_frames=3, n_class=2, acc_w=3), 10, None, False),
    ("multiclass", HDCConfig(D=2000,  n_feat=20, n_frames=5, n_class=5), 6, 8,    False),
    ("w32_d1024",  HDCConfig(D=1024,  W=32, n_feat=4, n_frames=2, n_class=3, n_levels=8), 6, None, True),
    ("oneclass",   HDCConfig(D=1000,  n_feat=3,  n_frames=1, n_class=1), 4, None, False),
]


@pytest.mark.parametrize("name,cfg,n_win,mw,bp", CASES, ids=[c[0] for c in CASES])
def test_rtl_matches_software(name, cfg, n_win, mw, bp):
    ops = scenarios.full_scenario(cfg, n_win=n_win, seed=len(name), model_words=mw)
    emu = rtl_sim.run_emulator(cfg, ops)
    rtl = rtl_sim.run_rtl(cfg, ops, WORK, name, backpressure=bp)

    assert len(rtl["outs"]) == len(emu["outs"]) > 0
    for i, (a, b) in enumerate(zip(rtl["outs"], emu["outs"])):
        assert a == b, f"result beat {i}: rtl={a[0]:08x}/{a[1]} sw={b[0]:08x}/{b[1]}"
    assert len(rtl["reads"]) == len(emu["reads"])
    for i, (a, b) in enumerate(zip(rtl["reads"], emu["reads"])):
        assert a == b, f"register read {i} @0x{a[0]:03x}: rtl={a[1]:08x} sw={b[1]:08x}"

    # the scenario must really have exercised on-device learning
    assert emu["emulator"].model.n_updates > 0
