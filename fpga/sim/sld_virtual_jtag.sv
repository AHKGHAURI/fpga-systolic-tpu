// Stand-in for Intel's Virtual JTAG block, for simulation only. The testbench
// calls scan() the way the laptop uses the cable.
`timescale 1ns / 1ps
module sld_virtual_jtag #(
    parameter     sld_auto_instance_index = "NO",
    parameter int sld_instance_index = 0,
    parameter int sld_ir_width = 1
) (
    output logic                    tck,
    output logic                    tdi,
    input  logic                    tdo,
    output logic [sld_ir_width-1:0] ir_in,
    input  logic [sld_ir_width-1:0] ir_out,
    output logic                    virtual_state_cdr,
    output logic                    virtual_state_sdr
);
    localparam int MAX = 8192;
    initial begin
        tck = 0; tdi = 0; ir_in = 0;
        virtual_state_cdr = 0; virtual_state_sdr = 0;
    end

    task automatic pulse;                // 24 MHz, the cable's top speed
        #20.8 tck = 1;
        #20.8 tck = 0;
    endtask

    // Send "length" bits and collect as many, lowest bit first.
    task automatic scan(input logic [sld_ir_width-1:0] ir, input int length,
                        input logic [MAX-1:0] send, output logic [MAX-1:0] got);
        got = '0;
        ir_in = ir;
        repeat (10) pulse();
        virtual_state_cdr = 1; pulse(); virtual_state_cdr = 0;
        virtual_state_sdr = 1;
        for (int i = 0; i < length + 1; i++) begin
            // The ARM processor's extra bit comes first, then our data.
            tdi = i == 0 ? 1'b0 : send[i-1];
            if (i < length) got[i] = tdo;
            pulse();
        end
        virtual_state_sdr = 0;
        repeat (3) pulse();
    endtask
endmodule
