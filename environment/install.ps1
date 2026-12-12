# Creates .venv in the project root and installs the laptop requirements.
# Usage (PowerShell, from the project root):  .\environment\install.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not (Test-Path ".venv")) { python -m venv .venv }
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r environment\requirements.txt
& ".\.venv\Scripts\python.exe" scripts\check_environment.py
Write-Host "Activate with:  .\.venv\Scripts\Activate.ps1"
