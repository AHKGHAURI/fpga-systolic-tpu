#!/bin/sh
# Free simulation without Questa. Install: sudo dnf install verilator
# Run from anywhere:  sh sim/run_verilator.sh
set -e
cd "$(dirname "$0")/.."
RTL="rtl/tpu_config.sv rtl/delay.sv rtl/pe.sv rtl/systolic_grid.sv rtl/rom.sv
     rtl/image_ram.sv rtl/relu.sv rtl/argmax.sv rtl/tpu_core.sv
     rtl/seven_seg.sv rtl/jtag_link.sv rtl/speed_meter.sv rtl/digit_tpu_top.sv
     sim/sld_virtual_jtag.sv"
for tb in tb_tpu_core tb_top tb_live; do
    echo "== $tb"
    verilator --binary --timing -Wno-fatal -Wno-WIDTHEXPAND -Wno-WIDTHTRUNC \
        --top-module $tb -Mdir "sim/build_$tb" $RTL "sim/$tb.sv" > "sim/$tb.log" 2>&1 \
        || { cat "sim/$tb.log"; exit 1; }
    "sim/build_$tb/V$tb"
done
