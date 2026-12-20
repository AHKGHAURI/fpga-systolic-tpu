// Plays the laptop: sends pictures over the cable, checks every number that
// comes back, and tries the reset button and the speed test.
`timescale 1ns / 1ps
module tb_live;
    import tpu_config::*;
    localparam int HZ = 500_000;         // a short "second" for the speed test
    localparam int FRAME = 16 + 8 + 784*8;

    logic       CLOCK_50 = 0;
    logic [1:0] KEY = 2'b11;
    logic [9:0] SW = 0;
    logic [9:0] LEDR;
    logic [6:0] HEX0, HEX1, HEX2, HEX3, HEX4, HEX5;
    digit_tpu_top #(.CLOCK_HZ(HZ)) dut (.*);
    always #10 CLOCK_50 = ~CLOCK_50;

    logic [COLS*8-1:0] images [0:TESTS*STEPS1-1];
    logic [31:0]       want_score [0:TESTS*10-1];
    logic [3:0]        want_digit [0:TESTS-1];

    int errors = 0;
    logic [8191:0] got, frame;

    function automatic int hex(logic [6:0] h);
        case (h)
            7'h40: return 0;  7'h79: return 1;  7'h24: return 2;
            7'h30: return 3;  7'h19: return 4;  7'h12: return 5;
            7'h02: return 6;  7'h78: return 7;  7'h00: return 8;
            7'h10: return 9;  default: return -1;
        endcase
    endfunction

    task automatic check(input logic ok, input string what);
        if (!ok) begin
            errors++;
            if (errors <= 10) $display("WRONG: %s", what);
        end
    endtask

    task automatic send(input int t, input logic [7:0] id, input int length);
        frame = '0;
        frame[23:0] = {id, 16'hA5C3};
        for (int s = 0; s < STEPS1; s++)
            frame[24 + s*COLS*8 +: COLS*8] = images[t*STEPS1 + s];
        dut.u_link.u_vjtag.scan(2'd1, length, frame, got);
    endtask

    task automatic read_result;
        #12000;                          // longer than one run
        dut.u_link.u_vjtag.scan(2'd2, 392, '0, got);
        check(got[15:0] == 16'h7D16, "result marker");
    endtask

    task automatic try_image(input int t, input logic [7:0] id);
        send(t, id, FRAME);
        read_result();
        check(got[23:16] == id, $sformatf("image %0d: number", t));
        check(got[27:24] == want_digit[t], $sformatf("image %0d: digit", t));
        check(got[47:32] == 448 || ROWS != 8 || COLS != 8,
              $sformatf("image %0d: %0d cycles", t, got[47:32]));
        for (int n = 0; n < 10; n++)
            check(got[72 + n*32 +: 32] == want_score[t*10 + n],
                  $sformatf("image %0d: score %0d", t, n));
        check(hex(HEX0) == int'(want_digit[t]) && hex(HEX2) == -1
              && LEDR[8] && LEDR[0], $sformatf("image %0d: displays", t));
    endtask

    int shown;
    initial begin
        $readmemh("grid_images.mem",   images);
        $readmemh("expect_scores.mem", want_score);
        $readmemh("expect_digits.mem", want_digit);
        KEY[0] = 0; #400 KEY[0] = 1; #400;

        for (int t = 0; t < TESTS; t++) try_image(t, 8'(t + 1));
        $display("Live: sent %0d pictures, %0d cycles each", TESTS, got[47:32]);
        $display("RESULT %h", got[391:0]);

        send(5, 8'd200, 3000);           // cut off half way: must be ignored
        read_result();
        check(got[23:16] == 8'(TESTS), "half a picture was used");
        try_image(5, 8'd201);

        KEY[0] = 0; #400;                // held in reset: no answers
        send(6, 8'd202, FRAME);
        read_result();
        check(got[23:16] == 0 && hex(HEX0) == -1, "answered while in reset");
        KEY[0] = 1; #400;
        try_image(6, 8'd203);

        SW[9] = 1;                       // speed test, 2 and a bit "seconds"
        #(2.5 * 1.0e9 / 50.0e6 * HZ);
        shown = 0;
        shown = hex(HEX5)*100000 + hex(HEX4)*10000 + hex(HEX3)*1000
              + hex(HEX2)*100 + hex(HEX1)*10 + hex(HEX0);
        $display("Speed test: %0d images in %0d cycles = %0d per second at 50 MHz",
                 shown, HZ, shown * (50_000_000 / HZ));
        check(shown > 800 && shown < 1000, "speed on the displays");
        check(LEDR[9], "speed test answers");
        send(7, 8'd204, FRAME);          // pictures are ignored meanwhile
        read_result();
        check(got[23:16] == 203 && got[28], "picture used in speed test");
        SW[9] = 0; #20000;
        try_image(7, 8'd205);

        SW[6:0] = 7'd42; #400;           // back to stored images
        KEY[1] = 0; #400 KEY[1] = 1; #20000;
        check(hex(HEX0) == int'(want_digit[42]) && hex(HEX5) == 4
              && hex(HEX4) == 2 && !LEDR[8], "stored image after live");

        if (errors == 0) $display("PASS: live link and speed test work");
        else             $display("FAIL: %0d checks", errors);
        $finish;
    end
endmodule
