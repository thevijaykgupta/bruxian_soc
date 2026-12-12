#!/bin/bash
# Build the PYNQ-Z2 overlay.  Requires Vivado (2022.1 - 2024.2):  source <Vivado>/settings64.sh
set -e
command -v vivado >/dev/null || { echo "ERROR: vivado not found on PATH (source settings64.sh first)"; exit 1; }
cd "$(dirname "$0")"
vivado -mode batch -source build.tcl -log build_vivado.log -journal build_vivado.jou -tclargs "$@"
