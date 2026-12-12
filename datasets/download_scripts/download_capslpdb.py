#!/usr/bin/env python3
"""Reproducible, checksum-verified download of a subset of the CAP Sleep Database.

Source  : https://physionet.org/content/capslpdb/1.0.0/
License : Open Data Commons Attribution License v1.0 (ODC-By 1.0)
Citation: Terzano MG et al., Sleep Med 2001;2(6):537-553; Goldberger AL et al.,
          PhysioBank/PhysioToolkit/PhysioNet, Circulation 2000;101(23):e215-e220.

IMPORTANT SCIENTIFIC LIMITATION (see datasets/DATASET_INVENTORY.md):
  * CAP Sleep records chin / submentalis EMG, NOT masseter EMG.
  * The .txt files hold sleep-stage and CAP (A-phase) annotations only.
    They contain NO bruxism-event labels.  Nothing in this project derives
    bruxism event labels from them.

Only the Python standard library is used.  Downloads are resumable and every
file is verified against the official SHA256SUMS.txt published by PhysioNet.

Usage:
    python download_capslpdb.py                 # default subset
    python download_capslpdb.py --records brux1 brux2 n1
    python download_capslpdb.py --verify-only
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "https://physionet.org/files/capslpdb/1.0.0/"
DEFAULT_RECORDS = ["brux1", "brux2", "n1", "n2", "n3", "n5"]
ROOT = Path(__file__).resolve().parents[1]            # .../datasets
RAW_DIR = ROOT / "raw" / "capslpdb"
META_DIR = ROOT / "metadata"
UA = "p34-dataset-fetch/1.0 (python-urllib)"


def _open(url: str, start: int = 0):
    headers = {"User-Agent": UA}
    if start:
        headers["Range"] = f"bytes={start}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_checksums() -> dict[str, str]:
    with _open(BASE_URL + "SHA256SUMS.txt") as r:
        text = r.read().decode("utf-8", "replace")
    (META_DIR / "capslpdb_SHA256SUMS.txt").write_text(text, encoding="utf-8")
    sums = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1]] = parts[0]
    return sums


def download(name: str, expected: str | None, retries: int = 8) -> dict:
    dest = RAW_DIR / name
    part = RAW_DIR / (name + ".part")
    if dest.exists() and expected and sha256_of(dest) == expected:
        return {"file": name, "status": "already-present", "bytes": dest.stat().st_size, "sha256": expected}
    for attempt in range(1, retries + 1):
        try:
            start = part.stat().st_size if part.exists() else 0
            with _open(BASE_URL + name, start) as r:
                if start and r.status != 206:      # server ignored Range -> restart
                    start = 0
                mode = "ab" if start else "wb"
                with part.open(mode) as fh:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        fh.write(chunk)
            got = sha256_of(part)
            if expected and got != expected:
                part.unlink()
                raise IOError(f"checksum mismatch for {name}: {got} != {expected}")
            part.replace(dest)
            return {"file": name, "status": "downloaded", "bytes": dest.stat().st_size,
                    "sha256": got, "checksum_verified": bool(expected)}
        except urllib.error.HTTPError as e:
            if e.code == 416 and part.exists():       # range past EOF: verify what we have
                got = sha256_of(part)
                if not expected or got == expected:
                    part.replace(dest)
                    return {"file": name, "status": "downloaded", "bytes": dest.stat().st_size,
                            "sha256": got, "checksum_verified": bool(expected)}
                part.unlink()
            if e.code == 404:
                return {"file": name, "status": "not-found-on-server"}
            print(f"  [{name}] attempt {attempt} failed: {e}", flush=True)
        except Exception as e:  # noqa: BLE001  (network errors: retry)
            print(f"  [{name}] attempt {attempt} failed: {e}", flush=True)
        time.sleep(min(60, 5 * attempt))
    return {"file": name, "status": "FAILED"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", nargs="+", default=DEFAULT_RECORDS)
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    META_DIR.mkdir(parents=True, exist_ok=True)
    sums = fetch_checksums()
    results = []
    for rec in args.records:
        for ext in (".txt", ".edf"):
            name = rec + ext
            exp = sums.get(name)
            if args.verify_only:
                p = RAW_DIR / name
                ok = p.exists() and exp is not None and sha256_of(p) == exp
                res = {"file": name, "status": "verified" if ok else "MISSING-OR-MISMATCH"}
            else:
                print(f"fetching {name} ...", flush=True)
                res = download(name, exp)
            print("  ->", res, flush=True)
            results.append(res)

    prov = {
        "dataset": "CAP Sleep Database v1.0.0",
        "source_url": "https://physionet.org/content/capslpdb/1.0.0/",
        "files_base_url": BASE_URL,
        "license": "Open Data Commons Attribution License v1.0",
        "retrieved_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "checksum_source": BASE_URL + "SHA256SUMS.txt",
        "files": results,
    }
    (META_DIR / "capslpdb_provenance.json").write_text(json.dumps(prov, indent=2), encoding="utf-8")
    bad = [r for r in results if r["status"] in ("FAILED", "MISSING-OR-MISMATCH")]
    print(f"done: {len(results) - len(bad)} ok, {len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
