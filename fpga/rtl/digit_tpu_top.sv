// DE10-Standard digit recogniser with three ways to use it:
//
//   Stored image  SW[6:0] picks one of 100 test images, KEY[1] runs it
//   Live          pictures arrive from the laptop over the USB-Blaster cable
//   Speed test    SW[9] up: runs the stored images non-stop
//
//                 Stored image       Live           Speed test
//   HEX5 HEX4     image number       off            images per second
//   HEX2          true digit         off              (all six displays)
//   HEX0          the answer         the answer
//   LEDR[9]       answer is correct  off            all answers match Python
//   LEDR[8]       off                on             off
//   LEDR[0]       finished           finished       off
//
//   KEY[0] resets everything.
module digit_tpu_top
    import tpu_config::*;
#(
    parameter int CLOCK_HZ = 50_000_000
) (
    input  logic       CLOCK_50,
    input  logic [1:0] KEY,
    input  logic [9:0] SW,
    output logic [9:0] LEDR,
    output logic [6:0] HEX0, HEX1, HEX2, HEX3, HEX4, HEX5
);
    logic clk;
    assign clk = CLOCK_50;

    // Buttons and switches change at any time, so pass them through two
    // registers before using them.
    logic [1:0] key_a, key_b;
    logic [9:0] sw_a, sw_b;
    logic       run_old, rst, run, speed;
    always_ff @(posedge clk) begin
        key_a   <= KEY;
        key_b   <= key_a;
        sw_a    <= SW;
        sw_b    <= sw_a;
        run_old <= key_b[1];
    end
    assign rst   = !key_b[0];           // buttons read 0 when pressed
    assign run   = run_old && !key_b[1];
    assign speed = sw_b[9];

    typedef enum logic [1:0] {IDLE, COPY, START, RUN} state_t;
    state_t             state;
    logic [6:0]         image, next_image;
    logic [IMG_AW:0]    count;
    logic [TEST_AW-1:0] rom_addr;
    logic               finished, busy, done, live, live_run, speed_run;
    logic [3:0]         digit, label, expected, answer;
    logic [9:0][31:0]   scores;
    logic [15:0]        cycles, timer;

    logic [COLS*8-1:0] rom_data;
    rom #(.WIDTH(COLS*8), .DEPTH(TESTS*STEPS1), .FILE("grid_images.mem"))
        u_images (.clk, .addr(rom_addr), .data(rom_data));
    rom #(.WIDTH(4), .DEPTH(TESTS), .FILE("grid_labels.mem"))
        u_labels (.clk, .addr(image), .data(label));
    rom #(.WIDTH(4), .DEPTH(TESTS), .FILE("expect_digits.mem"))
        u_expected (.clk, .addr(image), .data(expected));

    logic image_ok;
    assign image_ok   = int'(sw_b[6:0]) < TESTS;
    assign next_image = !speed ? sw_b[6:0]
                      : int'(image) >= TESTS - 1 ? 7'd0 : image + 7'd1;

    // ------------------------------------------------------ link to laptop
    logic              word_valid, word_ok, frame_ok;
    logic [IMG_AW-1:0] word_addr;
    logic [COLS*8-1:0] word_data;
    logic [7:0]        word_id, result_id;
    logic              all_match, rate_valid;
    logic [5:0][3:0]   rate;

    localparam int RESULT_BITS = 392;
    logic [RESULT_BITS-1:0] result;
    assign result = {scores,                                // 391:72
                     rate,                                  // 71:48  decimal
                     cycles,                                // 47:32
                     1'b0, all_match, rate_valid, speed,    // 31:28
                     answer,                                // 27:24
                     8'd0,                                  // 23:16  number
                     16'h7D16};                             // 15:0   marker

    jtag_link #(.RESULT_BITS(RESULT_BITS)) u_link (
        .clk, .rst, .word_valid, .word_addr, .word_data, .word_id,
        .result_id, .result);

    // Use a picture only if the TPU was free from its first word to its last.
    assign word_ok = word_valid && state == IDLE && !speed
                     && (word_addr == 0 || frame_ok);

    // ---------------------------------------------------------- controller
    always_ff @(posedge clk) begin
        if (rst) begin
            state     <= IDLE;
            finished  <= 1'b0;
            live      <= 1'b0;
            live_run  <= 1'b0;
            speed_run <= 1'b0;
            frame_ok  <= 1'b0;
            all_match <= 1'b1;
            image     <= '0;
            count     <= '0;
            rom_addr  <= '0;
            answer    <= '0;
            cycles    <= '0;
            result_id <= '0;
        end else begin
            if (word_valid)    frame_ok <= word_ok;
            if (state != IDLE) frame_ok <= 1'b0;

            case (state)
                // Copy a stored image into the TPU, or wait for a live one.
                IDLE: begin
                    live_run  <= 1'b0;
                    speed_run <= speed;
                    if (!speed) all_match <= 1'b1;
                    if (speed || (run && image_ok)) begin
                        image    <= next_image;
                        rom_addr <= TEST_AW'(int'(next_image) * STEPS1);
                        count    <= '0;
                        finished <= 1'b0;
                        live     <= 1'b0;
                        state    <= COPY;
                    end else if (word_ok && int'(word_addr) == STEPS1 - 1) begin
                        live_run <= 1'b1;
                        state    <= START;
                    end
                end
                COPY: begin
                    if (int'(count) < STEPS1 - 1) rom_addr <= rom_addr + 1'b1;
                    count <= count + 1'b1;
                    if (int'(count) == STEPS1 + 1) state <= START;
                end
                START: begin
                    timer <= 16'd1;
                    state <= RUN;
                end
                RUN: begin
                    timer <= timer + 1'b1;
                    if (done) begin
                        answer   <= digit;
                        cycles   <= timer;
                        finished <= !speed_run;
                        live     <= live_run;
                        if (live_run) result_id <= word_id;
                        if (speed_run && digit != expected) all_match <= 1'b0;
                        state    <= IDLE;
                    end
                end
            endcase
        end
    end

    // The stored image arrives 2 cycles after its address.
    logic copying;
    assign copying = state == COPY;
    tpu_core u_tpu (
        .clk, .rst,
        .img_we  (copying ? count >= 2 : word_ok),
        .img_addr(copying ? IMG_AW'(count - (IMG_AW + 1)'(2)) : word_addr),
        .img_data(copying ? rom_data : word_data),
        .start   (state == START),
        .busy, .done, .digit, .scores);

    speed_meter #(.CLOCK_HZ(CLOCK_HZ)) u_meter (
        .clk, .on(speed && !rst), .tick(speed_run && state == RUN && done),
        .valid(rate_valid), .rate);

    // ------------------------------------------------------------ displays
    logic stored;
    assign stored = !speed && !live;
    assign LEDR = {speed ? rate_valid && all_match
                         : stored && finished && answer == label,
                   live && !speed, 6'b0, busy, finished && !speed};

    logic [5:0]      on;
    logic [5:0][3:0] show;
    always_comb begin
        if (speed) begin
            on   = {6{rate_valid}};
            show = rate;
        end else begin
            on   = {{2{stored && image_ok}}, 1'b0, stored && finished,
                    1'b0, finished};
            show = {4'(sw_b[6:0] / 7'd10), 4'(sw_b[6:0] % 7'd10), 4'd0, label,
                    4'd0, answer};
        end
    end
    seven_seg u_hex0 (.on(on[0]), .digit(show[0]), .hex(HEX0));
    seven_seg u_hex1 (.on(on[1]), .digit(show[1]), .hex(HEX1));
    seven_seg u_hex2 (.on(on[2]), .digit(show[2]), .hex(HEX2));
    seven_seg u_hex3 (.on(on[3]), .digit(show[3]), .hex(HEX3));
    seven_seg u_hex4 (.on(on[4]), .digit(show[4]), .hex(HEX4));
    seven_seg u_hex5 (.on(on[5]), .digit(show[5]), .hex(HEX5));
endmodule
