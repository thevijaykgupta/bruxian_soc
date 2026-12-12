"""Checks on the generated FPGA overlay (skipped when no bitstream has been built)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "pynq_deployment" / "overlay"
HAVE_OVERLAY = (OVL / "hdc_bruxism.bit").exists() and (OVL / "hdc_bruxism.hwh").exists()
needs_overlay = pytest.mark.skipif(not HAVE_OVERLAY, reason="no overlay built (rtl/vivado/build.tcl needs Vivado)")


@needs_overlay
def test_overlay_files_are_consistent_and_match_driver():
    """bit/hwh from one build, built from the current RTL, timing met, driver-compatible."""
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_overlay.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-3000:]
    rep = json.loads((ROOT / "results" / "overlay_verification.json").read_text())
    assert rep["passed"] and all(rep["checks"].values())
    assert rep["notes"]["setup_wns_ns"] >= 0 and rep["notes"]["hold_whs_ns"] >= 0


@needs_overlay
def test_build_reports_exist_and_show_met_timing():
    rpt = ROOT / "rtl" / "vivado" / "reports"
    for name in ("utilization_impl.rpt", "timing_summary_impl.rpt", "clocks_impl.rpt", "drc_impl.rpt",
                 "route_status_impl.rpt", "ram_utilization_impl.rpt"):
        assert (rpt / name).stat().st_size > 0, name
    timing = (rpt / "timing_summary_impl.rpt").read_text(errors="replace")
    assert "All user specified timing constraints are met." in timing
    assert "# of nets with routing errors.......... :           0" in (rpt / "route_status_impl.rpt").read_text()


@needs_overlay
def test_post_implementation_netlist_matched_software():
    """Result of scripts/run_postimpl_sim.py (slow, needs Vivado; run separately)."""
    res = ROOT / "results" / "postimpl_simulation.json"
    if not res.exists():
        pytest.skip("post-implementation simulation has not been run (scripts/run_postimpl_sim.py)")
    rep = json.loads(res.read_text())
    assert rep["bit_exact_vs_software"], rep
    assert rep["result_beats"] > 0 and rep["update_passes_exercised"] > 0
