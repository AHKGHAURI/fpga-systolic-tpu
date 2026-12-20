# In Questa: cd to the fpga folder, then type:  do sim/run_questa.do
if {[file exists work]} { vdel -all }
vlib work
foreach f {tpu_config delay pe systolic_grid rom image_ram relu argmax tpu_core seven_seg digit_tpu_top} { vlog -sv rtl/$f.sv }
vlog -sv sim/tb_tpu_core.sv sim/tb_top.sv
vsim -voptargs=+acc tb_tpu_core
add wave -radix decimal /tb_tpu_core/*
add wave /tb_tpu_core/dut/state
onfinish stop
run -all
