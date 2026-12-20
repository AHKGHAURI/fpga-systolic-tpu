// Runs all 100 test images and compares every number with Python's answers:
// 32 layer 1 results, 10 scores and the digit, for each image.
`timescale 1ns / 1ps
module tb_tpu_core;
    import tpu_config::*;

    logic                 clk = 0, rst = 1, img_we = 0, start = 0;
    logic [IMG_AW-1:0]    img_addr = '0;
    logic [COLS-1:0][7:0] img_data = '0;
    logic                 busy, done;
    logic [3:0]           digit;
    logic [9:0][31:0]     scores;

    tpu_core dut (.*);
    always #10 clk = ~clk;                         // 50 MHz

    logic [COLS*8-1:0] images [0:TESTS*STEPS1-1];
    logic [7:0]        want_hidden [0:TESTS*32-1];
    logic [31:0]       want_score  [0:TESTS*10-1];
    logic [3:0]        want_digit  [0:TESTS-1];
    logic [3:0]        labels      [0:TESTS-1];

    int errors = 0, correct = 0, cycles = 0;

    initial begin
        $readmemh("grid_images.mem",   images);
        $readmemh("grid_labels.mem",   labels);
        $readmemh("expect_hidden.mem", want_hidden);
        $readmemh("expect_scores.mem", want_score);
        $readmemh("expect_digits.mem", want_digit);

        repeat (5) @(negedge clk);
        rst = 0;

        for (int t = 0; t < TESTS; t++) begin
            for (int s = 0; s < STEPS1; s++) begin
                img_we   = 1;
                img_addr = IMG_AW'(s);
                img_data = images[t*STEPS1 + s];
                @(negedge clk);
            end
            img_we = 0;
            start  = 1;
            @(negedge clk);
            start  = 0;
            cycles = 1;
            while (!done) begin
                @(negedge clk);
                cycles++;
                if (cycles > 60000) begin
                    $display("FAIL: image %0d never finished", t);
                    $finish;
                end
            end

            for (int n = 0; n < 32; n++)
                if (dut.hidden[n] !== want_hidden[t*32 + n]) begin
                    errors++;
                    if (errors <= 10)
                        $display("image %0d hidden[%0d]: got %0d, want %0d", t,
                                 n, dut.hidden[n], want_hidden[t*32 + n]);
                end
            for (int n = 0; n < 10; n++)
                if (dut.scores[n] !== want_score[t*10 + n]) begin
                    errors++;
                    if (errors <= 10)
                        $display("image %0d score[%0d]: got %0d, want %0d", t,
                                 n, $signed(dut.scores[n]),
                                 $signed(want_score[t*10 + n]));
                end
            if (digit !== want_digit[t]) begin
                errors++;
                $display("image %0d: got %0d, want %0d", t, digit,
                         want_digit[t]);
            end
            if (digit === labels[t]) correct++;
            @(negedge clk);
        end

        $display("Grid %0dx%0d: %0d cycles per image (%0d ns at 50 MHz)",
                 ROWS, COLS, cycles, cycles * 20);
        $display("Read the digit correctly: %0d of %0d", correct, TESTS);
        if (errors == 0) $display("PASS: every number matches Python");
        else             $display("FAIL: %0d numbers are different", errors);
        $finish;
    end
endmodule
