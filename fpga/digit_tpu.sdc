# The board's clock runs at 50 MHz (20 ns per cycle).
create_clock -name CLOCK_50 -period 20.000 [get_ports CLOCK_50]
derive_clock_uncertainty

# Buttons, switches, LEDs and displays are far slower than the clock.
set_false_path -from [get_ports {KEY[*] SW[*]}]
set_false_path -to   [get_ports {LEDR[*] HEX*}]

# The USB-Blaster cable has its own clock, at most 24 MHz. Data passes safely
# between the two clocks in jtag_link.sv.
create_clock -name altera_reserved_tck -period 40.000 [get_ports altera_reserved_tck]
set_clock_groups -asynchronous -group {CLOCK_50} -group {altera_reserved_tck}
set_input_delay  -clock altera_reserved_tck -clock_fall 3 [get_ports {altera_reserved_tdi altera_reserved_tms}]
set_output_delay -clock altera_reserved_tck -clock_fall 3 [get_ports altera_reserved_tdo]
