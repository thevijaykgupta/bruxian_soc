## =============================================================================
## pynq_z2.xdc -- constraints for the HDC bruxism accelerator on PYNQ-Z2
## Device: xc7z020clg400-1
##
## The accelerator has NO external PL pins: it talks to the Zynq PS only
## (AXI4-Lite on M_AXI_GP0, AXI-DMA on S_AXI_HP0, interrupt on IRQ_F2P).
## DDR and FIXED_IO pins are constrained by the processing_system7 IP itself.
## The PL clock (FCLK_CLK0) is created and constrained by the PS7 IP as well, so
## no create_clock is required here.
##
## Nothing below is needed for a functional build; the file exists so that the
## project has an explicit, documented constraint set.
## =============================================================================

## Optional debug: route "engine busy" to LED0 (PYNQ-Z2 LD0 = R14, LVCMOS33).
## To use it, export a `busy` port from the block design and uncomment:
# set_property -dict { PACKAGE_PIN R14 IOSTANDARD LVCMOS33 } [get_ports { busy_led }]

## Bitstream settings (PYNQ loads the full .bit through the FPGA manager)
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
