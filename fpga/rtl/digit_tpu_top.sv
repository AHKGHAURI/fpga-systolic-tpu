// DE10-Standard demo using 100 test images stored on the chip.
//
//   SW[6:0]     image number in binary, 0 to 99
//   KEY[1]      run            KEY[0]  reset
//   HEX5 HEX4   image number
//   HEX2        true digit
//   HEX0        the FPGA's answer
//   LEDR[0]     finished       LEDR[9] answer is correct
module digit_tpu_top
    import tpu_config::*;
(
    input  logic       CLOCK_50,
    input  logic [1:0] KEY,
    input  logic [6:0] SW,
    output logic [9:0] LEDR,
    output logic [6:0] HEX0, HEX1, HEX2, HEX3, HEX4, HEX5
);
    logic clk;
    assign clk = CLOCK_50;

    // Buttons and switches change at any time, so pass them through two
    // registers before using them.
    logic [1:0] key_a, key_b;
    logic [6:0] sw_a, sw_b;
    logic       run_old, rst, run;
    always_ff @(posedge clk) begin
        key_a   <= KEY;
        key_b   <= key_a;
        sw_a    <= SW;
        sw_b    <= sw_a;
        run_old <= key_b[1];
    end
    assign rst = !key_b[0];             // buttons read 0 when pressed
    assign run = run_old && !key_b[1];

    typedef enum logic [1:0] {IDLE, COPY, START, RUN} state_t;
    state_t            state;
    logic [6:0]        image;
    logic [IMG_AW:0]   count;
    logic [TEST_AW-1:0] rom_addr;
    logic              finished, busy, done;
    logic [3:0]        digit, label, answer;

    logic [COLS*8-1:0] rom_data;
    rom #(.WIDTH(COLS*8), .DEPTH(TESTS*STEPS1), .FILE("grid_images.mem"))
        u_images (.clk, .addr(rom_addr), .data(rom_data));
    rom #(.WIDTH(4), .DEPTH(TESTS), .FILE("grid_labels.mem"))
        u_labels (.clk, .addr(image), .data(label));

    logic image_ok;
    assign image_ok = int'(sw_b) < TESTS;

    // Copy the chosen image into the TPU, then start it.
    always_ff @(posedge clk) begin
        if (rst) begin
            state    <= IDLE;
            finished <= 1'b0;
            image    <= '0;
            count    <= '0;
            rom_addr <= '0;
            answer   <= '0;
        end else begin
            case (state)
                IDLE: if (run && image_ok) begin
                    image    <= sw_b;
                    rom_addr <= TEST_AW'(int'(sw_b) * STEPS1);
                    count    <= '0;
                    finished <= 1'b0;
                    state    <= COPY;
                end
                COPY: begin
                    if (int'(count) < STEPS1 - 1) rom_addr <= rom_addr + 1'b1;
                    count <= count + 1'b1;
                    if (int'(count) == STEPS1 + 1) state <= START;
                end
                START: state <= RUN;
                RUN: if (done) begin
                    answer   <= digit;
                    finished <= 1'b1;
                    state    <= IDLE;
                end
            endcase
        end
    end

    // The stored image arrives 2 cycles after its address.
    tpu_core u_tpu (
        .clk, .rst,
        .img_we  (state == COPY && count >= 2),
        .img_addr(IMG_AW'(count - (IMG_AW + 1)'(2))),
        .img_data(rom_data),
        .start   (state == START),
        .busy, .done, .digit);

    assign LEDR = {finished && answer == label, 7'b0, busy, finished};

    seven_seg u_hex0 (.on(finished), .digit(answer),           .hex(HEX0));
    seven_seg u_hex2 (.on(finished), .digit(label),            .hex(HEX2));
    seven_seg u_hex4 (.on(image_ok), .digit(4'(sw_b % 7'd10)), .hex(HEX4));
    seven_seg u_hex5 (.on(image_ok), .digit(4'(sw_b / 7'd10)), .hex(HEX5));
    assign HEX1 = 7'b1111111;
    assign HEX3 = 7'b1111111;
endmodule
