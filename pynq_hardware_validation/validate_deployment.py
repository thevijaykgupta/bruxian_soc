"""Non-destructive P34 PYNQ deployment package preflight (no board required)."""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "pynq_deployment"
NOTEBOOK_ORDER = [
    "01_hardware_self_test.ipynb",
    "02_model_init_and_inference.ipynb",
    "03_on_device_personalisation.ipynb",
    "04_benchmark.ipynb",
]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    problems: list[str] = []
    manifest_path = PACKAGE / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: dict[str, dict[str, object]] = manifest["files"]
    checked = 0

    for rel, expected in entries.items():
        path = PACKAGE / rel
        if not path.is_file():
            problems.append(f"missing packaged file: {rel}")
            continue
        data = path.read_bytes()
        checked += 1
        if len(data) != expected["bytes"] or sha256(data) != expected["sha256"]:
            problems.append(f"manifest mismatch: {rel}")

    notebooks = PACKAGE / "notebooks"
    actual_order = sorted(p.name for p in notebooks.glob("*.ipynb"))
    if actual_order != NOTEBOOK_ORDER:
        problems.append(f"notebook set/order mismatch: {actual_order}")
    for name in NOTEBOOK_ORDER:
        path = notebooks / name
        if not path.is_file():
            problems.append(f"missing notebook: {name}")
            continue
        nb = json.loads(path.read_text(encoding="utf-8"))
        if nb.get("nbformat") != 4 or not isinstance(nb.get("cells"), list):
            problems.append(f"invalid notebook format: {name}")
        if any(cell.get("cell_type") == "code" and cell.get("execution_count") is not None
               for cell in nb.get("cells", [])):
            problems.append(f"notebook contains stored execution state: {name}")

    expected_package = {
        "overlay/hdc_bruxism.bit",
        "overlay/hdc_bruxism.hwh",
        "drivers/hdc_bruxism.py",
        "data/demo_user.npz",
        "data/factory_model_D2000.npz",
        "data/quantizer.json",
        *(f"notebooks/{name}" for name in NOTEBOOK_ORDER),
    }
    for rel in expected_package:
        if not (PACKAGE / rel).is_file():
            problems.append(f"required deployment input absent: {rel}")

    archive = ROOT / "P34_PYNQ2_FINAL_DEPLOYMENT.zip"
    checksum_file = ROOT / "P34_PYNQ2_FINAL_DEPLOYMENT.zip.sha256"
    if not archive.is_file() or not checksum_file.is_file():
        problems.append("deployment ZIP or checksum sidecar missing")
    else:
        archive_hash = sha256(archive.read_bytes())
        expected_zip_hash = checksum_file.read_text(encoding="utf-8").split()[0].lower()
        if archive_hash != expected_zip_hash:
            problems.append("deployment ZIP does not match its SHA-256 sidecar")
        with zipfile.ZipFile(archive) as zf:
            bad_member = zf.testzip()
            if bad_member:
                problems.append(f"ZIP CRC failure: {bad_member}")
            names = set(zf.namelist())
            zip_rel = {n.removeprefix("pynq_deployment/") for n in names
                       if n.startswith("pynq_deployment/")}
            wanted_rel = set(entries) | {"MANIFEST.json"}
            if zip_rel != wanted_rel:
                problems.append(
                    f"ZIP/package file-set mismatch: {len(zip_rel)} archived, "
                    f"{len(wanted_rel)} expected"
                )
            for rel in sorted(set(entries) & zip_rel):
                if sha256(zf.read("pynq_deployment/" + rel)) != entries[rel]["sha256"]:
                    problems.append(f"ZIP content differs from package manifest: {rel}")
            if "pynq_deployment/MANIFEST.json" in names:
                if zf.read("pynq_deployment/MANIFEST.json") != manifest_path.read_bytes():
                    problems.append("ZIP MANIFEST.json differs from package MANIFEST.json")
            else:
                problems.append("ZIP is missing pynq_deployment/MANIFEST.json")

    print(f"Project: {ROOT}")
    print(f"Manifest files verified: {checked}/{len(entries)}")
    print("Notebook sequence:", " -> ".join(NOTEBOOK_ORDER))
    print("Overlay parameters: D=2000 W=40 features=8 frames=4 levels=16 classes=2 ACC_W=8")
    print("Design interfaces: AXI4-Lite + simple-mode AXI DMA; FCLK0=100 MHz")
    if problems:
        for issue in problems:
            print("FAIL:", issue)
        return 1
    print("ZIP checksum, archive CRC, archive contents, manifest hashes, and notebook metadata: PASS")
    print("This preflight does not load or emulate the FPGA and is not a hardware validation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
