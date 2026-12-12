#!/bin/bash
# Open-source resource ESTIMATE with Yosys (synth_xilinx, 7-series).  NOT a Vivado result.
# Usage: yosys_estimate.sh <D> [N_FEAT] [N_FRAMES] [N_CLASS] [ACC_W] [W]
# (relative paths only: the project path may contain spaces)
set -e
D=${1:-2000}; F=${2:-8}; T=${3:-4}; C=${4:-2}; A=${5:-8}; W=${6:-40}
cd "$(dirname "$0")/../.."
mkdir -p build/yosys
yosys -q -l build/yosys/yosys_D${D}.log -p "
  read_verilog -defer rtl/src/hdc_primitives.v rtl/src/hdc_bruxism_core.v rtl/src/hdc_bruxism_top.v;
  chparam -set D $D -set N_FEAT $F -set N_FRAMES $T -set N_CLASS $C -set ACC_W $A -set W $W hdc_bruxism_top;
  synth_xilinx -family xc7 -top hdc_bruxism_top;
  tee -o build/yosys/yosys_D${D}.stat stat" > /dev/null
grep -E "LUT[1-6]|FD[RSCP]E|RAMB|CARRY4|MUXF|DSP48|RAM[0-9]+[XM]|Number of cells" build/yosys/yosys_D${D}.stat
