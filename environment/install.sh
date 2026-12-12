#!/bin/bash
# Creates .venv in the project root and installs the laptop requirements (Linux / WSL / macOS).
set -e
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r environment/requirements.txt
.venv/bin/python scripts/check_environment.py
echo "Activate with:  source .venv/bin/activate"
