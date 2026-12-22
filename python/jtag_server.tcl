# Passes pictures from Python to the FPGA. fpga_link.py starts this with
# quartus_stp; you don't need to run it yourself.
#
# Reads one picture per line (hex) and prints one result per line (hex).
# Every line for Python starts with "TPU", because Quartus prints other text.
# Quartus holds back normal "puts" text until it exits, so write to the output
# directly.
if {$::tcl_platform(platform) eq "windows"} {
    set out stderr
} else {
    set out [open /dev/stdout w]
}
proc say {text} { puts $::out "TPU $text"; flush $::out }

proc open_board {} {
    if {[catch {get_hardware_names} cables]} { set cables {} }
    foreach cable $cables {
        foreach device [get_device_names -hardware_name $cable] {
            # The chain also holds the board's ARM processor (SOCVHPS).
            if {![string match "*SOCVHPS*" $device]} {
                open_device -hardware_name $cable -device_name $device
                return "$cable, $device"
            }
        }
    }
    error "no board found: is it switched on and the USB cable plugged in?"
}

# Sends a picture, then reads until the result carries the same number.
proc run_picture {picture bits result_bits} {
    set id [string range $picture end-5 end-4]
    device_lock -timeout 2000
    set code [catch {
        device_virtual_ir_shift -instance_index 0 -ir_value 1 -no_captured_ir_value
        device_virtual_dr_shift -instance_index 0 -length $bits \
            -dr_value $picture -value_in_hex -no_captured_dr_value
        device_virtual_ir_shift -instance_index 0 -ir_value 2 -no_captured_ir_value
        for {set i 0} {$i < 5} {incr i} {
            set result [device_virtual_dr_shift -instance_index 0 \
                -length $result_bits -value_in_hex \
                -dr_value [string repeat 0 [expr {$result_bits / 4}]]]
            if {[string equal -nocase [string range $result end-5 end-4] $id]} break
        }
        set result
    } answer]
    catch {device_unlock}
    if {$code} { error $answer }
    return $answer
}

if {[catch {open_board} answer]} {
    say "error $answer"
    exit 1
}
say "ready $answer"
while {[gets stdin line] >= 0} {
    if {[catch {run_picture $line 6296 392} answer]} {
        say "error $answer"
        break                   ;# Python starts a fresh connection
    } else {
        say "result $answer"
    }
}
catch {close_device}
