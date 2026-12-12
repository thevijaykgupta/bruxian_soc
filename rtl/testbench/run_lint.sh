#!/bin/bash
# Static lint of the synthesizable RTL with Verilator (all six dimensions).
cd "$(dirname "$0")/../.."
rc=0
for D in 1000 2000 4000 6000 8000 10000; do
  if verilator --lint-only -Wall -Wno-DECLFILENAME -Wno-WIDTH -Wno-UNUSED -Wno-PINCONNECTEMPTY -Wno-MULTITOP \
       -GD=$D --top-module hdc_bruxism_top rtl/src/hdc_primitives.v rtl/src/hdc_bruxism_core.v rtl/src/hdc_bruxism_top.v 2> build/lint_D$D.log; then
    echo "lint D=$D: clean"
  else echo "lint D=$D: ISSUES (build/lint_D$D.log)"; head -20 build/lint_D$D.log; rc=1; fi
done
exit $rc
