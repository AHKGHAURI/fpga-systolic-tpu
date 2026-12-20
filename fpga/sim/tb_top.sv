// Presses the board's buttons for a few images and reads the displays.
`timescale 1ns / 1ps
module tb_top;
    import tpu_config::*;
    logic       CLOCK_50 = 0;
    logic [1:0] KEY = 2'b11;
    logic [9:0] SW = 0;
    logic [9:0] LEDR;
    logic [6:0] HEX0, HEX1, HEX2, HEX3, HEX4, HEX5;

    digit_tpu_top dut (.*);
    always #10 CLOCK_50 = ~CLOCK_50;

    function automatic int read_hex(logic [6:0] h);
        case (h)
            7'h40: return 0;  7'h79: return 1;  7'h24: return 2;
            7'h30: return 3;  7'h19: return 4;  7'h12: return 5;
            7'h02: return 6;  7'h78: return 7;  7'h00: return 8;
            7'h10: return 9;  default: return -1;
        endcase
    endfunction

    logic [3:0] want_digit [0:TESTS-1], labels [0:TESTS-1];
    int errors = 0;
    initial begin
        $readmemh("expect_digits.mem", want_digit);
        $readmemh("grid_labels.mem", labels);
        KEY[0] = 0; repeat (10) @(negedge CLOCK_50); KEY[0] = 1;
        for (int t = 0; t < TESTS; t++) begin
            SW = 10'(t);
            repeat (5) @(negedge CLOCK_50);
            KEY[1] = 0; repeat (20) @(negedge CLOCK_50); KEY[1] = 1;
            for (int i = 0; i < 60000 && !LEDR[0]; i++) @(negedge CLOCK_50);
            repeat (5) @(negedge CLOCK_50);
            if (read_hex(HEX0) != int'(want_digit[t]) || !LEDR[0]
                || read_hex(HEX2) != int'(labels[t])
                || read_hex(HEX5) * 10 + read_hex(HEX4) != t
                || LEDR[9] != (want_digit[t] == labels[t])) begin
                errors++;
                $display("image %0d: shows %0d %0d %0d, want %0d %0d", t,
                    read_hex(HEX5)*10 + read_hex(HEX4), read_hex(HEX2),
                    read_hex(HEX0), labels[t], want_digit[t]);
            end
        end
        if (errors == 0) $display("PASS: displays are right for all images");
        else             $display("FAIL: %0d images", errors);
        $finish;
    end
endmodule
