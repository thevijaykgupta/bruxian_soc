"""Execute every PYNQ notebook's code cells on the software emulator, and check
that the deployment package is in sync with the single sources of truth."""
import hashlib
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEP = ROOT / "pynq_deployment"
NB_DIR = DEP / "notebooks"
NOTEBOOKS = sorted(NB_DIR.glob("*.ipynb"))


@pytest.mark.parametrize("nb", NOTEBOOKS, ids=[n.stem for n in NOTEBOOKS])
def test_notebook_runs_on_emulator(nb, tmp_path, monkeypatch):
    if not (DEP / "data" / "demo_user.npz").exists():
        pytest.skip("demo data missing: run scripts/build_pynq_package.py")
    cells = json.loads(nb.read_text(encoding="utf-8"))["cells"]
    monkeypatch.chdir(NB_DIR)
    ns = {"__name__": "__notebook__"}
    try:
        for i, c in enumerate(cells):
            if c["cell_type"] == "code":
                exec(compile("".join(c["source"]), f"{nb.name}[cell {i}]", "exec"), ns)
    finally:
        for junk in ("user_model.npz", "board_measurements.json"):
            if (NB_DIR / junk).exists():
                os.remove(NB_DIR / junk)
    assert ns["ON_BOARD"] is False            # a laptop run must never masquerade as hardware


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_deployment_copies_match_sources():
    pairs = [(ROOT / "rtl" / "src", DEP / "rtl" / "src", "*.v"),
             (ROOT / "src" / "p34hdc", DEP / "python" / "p34hdc", "*.py")]
    n = 0
    for src, dst, pat in pairs:
        for p in src.rglob(pat):
            q = dst / p.relative_to(src)
            assert q.exists(), f"{q} missing: run scripts/build_pynq_package.py"
            assert _sha(p) == _sha(q), f"{q} is stale: run scripts/build_pynq_package.py"
            n += 1
    assert n > 10


def test_no_fabricated_overlay():
    """A bitstream may only exist together with its hardware hand-off and build record."""
    bit, hwh, info = (DEP / "overlay" / f for f in ("hdc_bruxism.bit", "hdc_bruxism.hwh", "BUILD_INFO.txt"))
    if bit.exists():
        assert hwh.exists() and info.exists() and bit.stat().st_size > 1_000_000
