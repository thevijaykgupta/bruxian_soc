# ==============================================================================
# build.tcl -- Vivado project + block design + bitstream for PYNQ-Z2 (xc7z020clg400-1)
#
#   Executed with Vivado 2024.1 (see pynq_deployment/overlay/BUILD_INFO.txt for the last build).
#
# Usage (Vivado 2022.1 - 2024.2, from this directory):
#     vivado -mode batch -source build.tcl
#     vivado -mode batch -source build.tcl -tclargs D 4000 N_FEAT 8 N_FRAMES 4 N_CLASS 2
#     vivado -mode batch -source build.tcl -tclargs STOP_AFTER synth
#
# Outputs:
#     build_vivado/                         Vivado project
#     reports/utilization_impl.rpt          (parsed by experiments/hardware_benchmarks)
#     reports/timing_summary_impl.rpt
#     reports/power_impl.rpt                vendor ESTIMATE, not a measurement
#     ../../pynq_deployment/overlay/hdc_bruxism.bit + .hwh
# ==============================================================================

# ---------------- parameters ----------------
array set P {
    D 2000  W 40  N_FEAT 8  N_FRAMES 4  N_LEVELS 16  N_CLASS 2  ACC_W 8
    FCLK_MHZ 100  STOP_AFTER bitstream  JOBS 4  PROJ_DIR ""
}
foreach {k v} $argv { set P($k) $v }

set here      [file dirname [file normalize [info script]]]
set rtl_dir   [file normalize "$here/../src"]
set xdc_dir   [file normalize "$here/../constraints"]
# Vivado run directories must not contain spaces and should be short (Windows path limit).
# If this checkout lives under a path with spaces, build in <home>/p34_vivado_build instead.
if {$P(PROJ_DIR) ne ""} {
    set proj_dir [file normalize $P(PROJ_DIR)]
} elseif {[string first " " $here] >= 0} {
    set home [expr {[info exists ::env(USERPROFILE)] ? $::env(USERPROFILE) : $::env(HOME)}]
    set proj_dir [file normalize "$home/p34_vivado_build"]
    puts "INFO: project path contains spaces -> building in $proj_dir"
} else {
    set proj_dir "$here/build_vivado"
}
set rpt_final "$here/reports"
# inside the copied deployment package the overlay folder is two levels up
if {[file exists "$here/../../START_HERE_PYNQ.md"]} {
    set ovl_dir [file normalize "$here/../../overlay"]
} else {
    set ovl_dir [file normalize "$here/../../pynq_deployment/overlay"]
}
set proj_name "hdc_bruxism"
set bd_name   "hdc_bruxism"
set part      "xc7z020clg400-1"

file mkdir $rpt_final
file mkdir $ovl_dir

puts "=== P34 HDC accelerator: D=$P(D) W=$P(W) F=$P(N_FEAT) T=$P(N_FRAMES) C=$P(N_CLASS) ACC_W=$P(ACC_W) @ $P(FCLK_MHZ) MHz ==="

# ---------------- project ----------------
# PYNQ-Z2 board definition shipped with this project (Xilinx Board Store, TUL pynq-z2 A.0).
# Vivado copies of the board files, if installed, are found as well.
create_project -force $proj_name $proj_dir -part $part
set rpt_dir "$proj_dir/reports"
file mkdir $rpt_dir
proc publish_reports {} {
    global rpt_dir rpt_final
    foreach f [glob -nocomplain -directory $rpt_dir *] { file copy -force $f [file join $rpt_final [file tail $f]] }
}
set_property target_language Verilog [current_project]

# PYNQ-Z2 processor configuration: the official board preset (Xilinx Board Store,
# TUL pynq-z2 A.0) converted to a parameter list by scripts/gen_ps7_preset.py.
# No Vivado board files are required, so the build works on a stock installation.
source [file join $here pynq_z2_ps7_preset.tcl]

# ---------------- block design ----------------
# ORDER MATTERS (Vivado 2024.1): the block design is created BEFORE any source file is added.
# Vivado loads its IP-integrator rule scripts with paths relative to the process working
# directory; the background compile-order task started by add_files can change that directory
# mid-load, which shows up as random "couldn't read file utils*.tcl" / "invalid command name
# bd::utils::..." errors.  Creating the design first, from Vivado's own script directory, and
# re-loading the helpers if any is missing makes the flow deterministic.
set ipi_dir ""
if {[info exists ::env(XILINX_VIVADO)]} { set ipi_dir "$::env(XILINX_VIVADO)/scripts/ipintegrator" }
if {[file isdirectory $ipi_dir]} { cd $ipi_dir }
if {[catch {create_bd_design $bd_name} bd_msg]} {
    if {[llength [get_bd_designs -quiet $bd_name]] == 0} { error "create_bd_design failed: $bd_msg" }
    puts "WARNING: create_bd_design reported rule-initialisation errors; the design exists, continuing."
    current_bd_design $bd_name
}
set tries 0
while {[llength [info commands ::bd::utils::dbg]] == 0 || [llength [info commands ::bd::utils::is_empty]] == 0} {
    incr tries
    if {$tries > 5 || ![file isdirectory $ipi_dir]} { error "IP-integrator helper scripts could not be loaded" }
    puts "INFO: re-loading IP-integrator helper scripts (attempt $tries)"
    cd $ipi_dir
    catch {source -notrace "$ipi_dir/init.tcl"}
}
cd $proj_dir

# Stage sources inside the (space-free) build directory: Vivado commands and run scripts
# mis-parse paths containing spaces.  The staged copies are byte-identical to rtl/src.
set stage "$proj_dir/staged_src"
file mkdir $stage
foreach f {hdc_primitives.v hdc_bruxism_core.v hdc_bruxism_top.v} {
    file copy -force [file join $rtl_dir $f] [file join $stage $f]
}
file copy -force [file join $xdc_dir pynq_z2.xdc] [file join $stage pynq_z2.xdc]
add_files -norecurse [list "$stage/hdc_primitives.v" "$stage/hdc_bruxism_core.v" "$stage/hdc_bruxism_top.v"]
add_files -fileset constrs_1 -norecurse [list "$stage/pynq_z2.xdc"]
update_compile_order -fileset sources_1

# -- Zynq PS
set ps [create_bd_cell -type ip -vlnv xilinx.com:ip:processing_system7 processing_system7_0]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 \
    -config {make_external "FIXED_IO, DDR" Master "Disable" Slave "Disable"} $ps
# Apply the PYNQ-Z2 preset.  Derived / read-only parameters in the board file are
# rejected by the IP; they are counted and listed, never silently ignored.
set n_ok 0
set rejected {}
foreach {name value} $pynq_z2_ps7_preset {
    if {[catch {set_property $name $value $ps} msg]} { lappend rejected $name } else { incr n_ok }
}
puts "INFO: PYNQ-Z2 PS7 preset: $n_ok parameters applied, [llength $rejected] rejected (derived/read-only)"
if {[llength $rejected] > 0} { puts "INFO: rejected preset parameters: $rejected" }
foreach {name expect} {CONFIG.PCW_UIPARAM_DDR_PARTNO {MT41J256M16 RE-125} CONFIG.PCW_CRYSTAL_PERIPHERAL_FREQMHZ 50} {
    set got [get_property $name $ps]
    if {$got ne $expect} { error "PS7 preset check failed: $name = '$got', expected '$expect'" }
}
set_property -dict [list \
    CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ $P(FCLK_MHZ) \
    CONFIG.PCW_USE_M_AXI_GP0 {1} \
    CONFIG.PCW_USE_S_AXI_HP0 {1} \
    CONFIG.PCW_USE_FABRIC_INTERRUPT {1} \
    CONFIG.PCW_IRQ_F2P_INTR {1} \
] $ps

# -- AXI DMA (simple mode, 32-bit streams, 26-bit length register = 64 MB transfers)
set dma [create_bd_cell -type ip -vlnv xilinx.com:ip:axi_dma axi_dma_0]
set_property -dict [list \
    CONFIG.c_include_sg {0} \
    CONFIG.c_sg_include_stscntrl_strm {0} \
    CONFIG.c_sg_length_width {26} \
    CONFIG.c_m_axi_mm2s_data_width {32} \
    CONFIG.c_m_axis_mm2s_tdata_width {32} \
    CONFIG.c_m_axi_s2mm_data_width {32} \
    CONFIG.c_include_mm2s_dre {0} \
    CONFIG.c_include_s2mm_dre {0} \
    CONFIG.c_mm2s_burst_size {16} \
    CONFIG.c_s2mm_burst_size {16} \
] $dma

# -- HDC accelerator (RTL module reference; no IP packaging step needed)
set hdc [create_bd_cell -type module -reference hdc_bruxism_top hdc_bruxism_0]
set_property -dict [list \
    CONFIG.D $P(D) CONFIG.W $P(W) CONFIG.N_FEAT $P(N_FEAT) CONFIG.N_FRAMES $P(N_FRAMES) \
    CONFIG.N_LEVELS $P(N_LEVELS) CONFIG.N_CLASS $P(N_CLASS) CONFIG.ACC_W $P(ACC_W) \
] $hdc

# -- streams: PS memory -> DMA MM2S -> HDC -> DMA S2MM -> PS memory
connect_bd_intf_net [get_bd_intf_pins axi_dma_0/M_AXIS_MM2S] [get_bd_intf_pins hdc_bruxism_0/s_axis]
connect_bd_intf_net [get_bd_intf_pins hdc_bruxism_0/m_axis]  [get_bd_intf_pins axi_dma_0/S_AXIS_S2MM]

# -- AXI-Lite control (GP0) and DMA memory access (HP0)
apply_bd_automation -rule xilinx.com:bd_rule:axi4 -config { Clk_master {Auto} Clk_slave {Auto} Clk_xbar {Auto} \
    Master {/processing_system7_0/M_AXI_GP0} Slave {/axi_dma_0/S_AXI_LITE} ddr_seg {Auto} intc_ip {New AXI Interconnect} master_apm {0}} \
    [get_bd_intf_pins axi_dma_0/S_AXI_LITE]
apply_bd_automation -rule xilinx.com:bd_rule:axi4 -config { Clk_master {Auto} Clk_slave {Auto} Clk_xbar {Auto} \
    Master {/processing_system7_0/M_AXI_GP0} Slave {/hdc_bruxism_0/s_axi} ddr_seg {Auto} intc_ip {Auto} master_apm {0}} \
    [get_bd_intf_pins hdc_bruxism_0/s_axi]
apply_bd_automation -rule xilinx.com:bd_rule:axi4 -config { Clk_master {Auto} Clk_slave {Auto} Clk_xbar {Auto} \
    Master {/axi_dma_0/M_AXI_MM2S} Slave {/processing_system7_0/S_AXI_HP0} ddr_seg {Auto} intc_ip {New AXI Interconnect} master_apm {0}} \
    [get_bd_intf_pins processing_system7_0/S_AXI_HP0]
apply_bd_automation -rule xilinx.com:bd_rule:axi4 -config { Clk_master {Auto} Clk_slave {Auto} Clk_xbar {Auto} \
    Master {/axi_dma_0/M_AXI_S2MM} Slave {/processing_system7_0/S_AXI_HP0} ddr_seg {Auto} intc_ip {Auto} master_apm {0}} \
    [get_bd_intf_pins axi_dma_0/M_AXI_S2MM]

# -- interrupts: {hdc irq, dma s2mm, dma mm2s} -> IRQ_F2P (optional; the driver polls)
set cc [create_bd_cell -type ip -vlnv xilinx.com:ip:xlconcat xlconcat_0]
set_property CONFIG.NUM_PORTS {3} $cc
connect_bd_net [get_bd_pins axi_dma_0/mm2s_introut] [get_bd_pins xlconcat_0/In0]
connect_bd_net [get_bd_pins axi_dma_0/s2mm_introut] [get_bd_pins xlconcat_0/In1]
connect_bd_net [get_bd_pins hdc_bruxism_0/irq]      [get_bd_pins xlconcat_0/In2]
connect_bd_net [get_bd_pins xlconcat_0/dout]        [get_bd_pins processing_system7_0/IRQ_F2P]

assign_bd_address
regenerate_bd_layout
validate_bd_design
save_bd_design

puts "--- address map ---"
foreach seg [get_bd_addr_segs -of_objects [get_bd_addr_spaces processing_system7_0/Data]] {
    puts [format "  %-60s offset=%s range=%s" $seg [get_property OFFSET $seg] [get_property RANGE $seg]]
}

# ---------------- wrapper ----------------
set bd_file [get_files "$bd_name.bd"]
generate_target all $bd_file
set wrapper [make_wrapper -files $bd_file -top]
add_files -norecurse $wrapper
set_property top "${bd_name}_wrapper" [current_fileset]
update_compile_order -fileset sources_1

# ---------------- synthesis ----------------
launch_runs synth_1 -jobs $P(JOBS)
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} { error "synthesis failed" }
open_run synth_1 -name synth_1
report_utilization -hierarchical -file "$rpt_dir/utilization_synth.rpt"
close_design
publish_reports
if {$P(STOP_AFTER) eq "synth"} { puts "Stopped after synthesis as requested."; return }

# ---------------- implementation + bitstream ----------------
launch_runs impl_1 -to_step write_bitstream -jobs $P(JOBS)
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { error "implementation failed" }

open_run impl_1
report_utilization                  -file "$rpt_dir/utilization_impl.rpt"
report_utilization -hierarchical    -file "$rpt_dir/utilization_impl_hier.rpt"
report_timing_summary -max_paths 10 -file "$rpt_dir/timing_summary_impl.rpt"
report_power                        -file "$rpt_dir/power_impl.rpt"
report_clocks                       -file "$rpt_dir/clocks_impl.rpt"
report_clock_utilization            -file "$rpt_dir/clock_utilization_impl.rpt"
report_ram_utilization              -file "$rpt_dir/ram_utilization_impl.rpt"
report_drc                          -file "$rpt_dir/drc_impl.rpt"
report_methodology                  -file "$rpt_dir/methodology_impl.rpt"
report_route_status                 -file "$rpt_dir/route_status_impl.rpt"
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
set whs [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold]]
puts "RESULT: setup WNS = $wns ns, hold WHS = $whs ns at $P(FCLK_MHZ) MHz"
publish_reports
if {$wns < 0 || $whs < 0} {
    # never publish a bitstream that fails timing
    foreach f {hdc_bruxism.bit hdc_bruxism.hwh BUILD_INFO.txt} { file delete -force [file join $ovl_dir $f] }
    error "TIMING NOT MET (WNS=$wns, WHS=$whs). No overlay was published. Fix the RTL or rebuild with -tclargs FCLK_MHZ <lower>."
}

# ---------------- PYNQ overlay files ----------------
set bit "$proj_dir/$proj_name.runs/impl_1/${bd_name}_wrapper.bit"
set hwh_candidates [list \
    "$proj_dir/$proj_name.gen/sources_1/bd/$bd_name/hw_handoff/$bd_name.hwh" \
    "$proj_dir/$proj_name.srcs/sources_1/bd/$bd_name/hw_handoff/$bd_name.hwh" ]
publish_reports
file copy -force $bit [file join $ovl_dir hdc_bruxism.bit]
set copied 0
foreach h $hwh_candidates { if {[file exists $h]} { file copy -force $h [file join $ovl_dir hdc_bruxism.hwh]; set copied 1; break } }
if {!$copied} { puts "WARNING: .hwh not found automatically; locate $bd_name.hwh in the project and copy it next to the .bit" }

set fh [open [file join $ovl_dir BUILD_INFO.txt] w]
puts $fh "Generated by rtl/vivado/build.tcl with Vivado [version -short]"
puts $fh "date: [clock format [clock seconds]]"
puts $fh "part: $part   FCLK: $P(FCLK_MHZ) MHz   setup WNS: $wns ns   hold WHS: $whs ns"
foreach f {hdc_primitives.v hdc_bruxism_core.v hdc_bruxism_top.v} {
    set fd [open [file join $stage $f] rb]; set data [read $fd]; close $fd
    puts $fh "rtl: $f bytes=[string length $data] crc32=[format %08x [zlib crc32 $data]]"
}
puts $fh "parameters: D=$P(D) W=$P(W) N_FEAT=$P(N_FEAT) N_FRAMES=$P(N_FRAMES) N_LEVELS=$P(N_LEVELS) N_CLASS=$P(N_CLASS) ACC_W=$P(ACC_W)"
close $fh
puts "=== DONE: overlay written to $ovl_dir (hdc_bruxism.bit / hdc_bruxism.hwh) ==="
