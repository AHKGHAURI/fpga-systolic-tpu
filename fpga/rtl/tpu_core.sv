// The accelerator: write an image, pulse start, wait for done, read digit.
module tpu_core
    import tpu_config::*;
(
    input  logic                  clk,
    input  logic                  rst,
    // Image input: STEPS1 words of COLS pixels, only while not busy
    input  logic                  img_we,
    input  logic [IMG_AW-1:0]     img_addr,
    input  logic [COLS-1:0][7:0]  img_data,
    input  logic                  start,
    output logic                  busy,
    output logic                  done,     // 1-cycle pulse
    output logic [3:0]            digit,
    output logic [9:0][31:0]      scores    // steady until the next run
);
    typedef enum logic [2:0] {IDLE, FEED, DRAIN, PICK, WAIT_PICK} state_t;
    state_t state;

    logic               layer2;             // 0: layer 1, 1: layer 2
    logic [IMG_AW-1:0]  step;               // position within a group
    logic [GROUP_W-1:0] group;              // which ROWS neurons
    logic [WGT_AW-1:0]  waddr;              // simply counts up

    logic [HIDDEN-1:0][7:0]   hidden;       // layer 1 results
    logic [SCORES-1:0][31:0]  totals;       // layer 2 results
    assign scores = totals[9:0];

    logic last_step, last_group;
    assign last_step  = step  == (layer2 ? IMG_AW'(STEPS2 - 1)
                                         : IMG_AW'(STEPS1 - 1));
    assign last_group = group == (layer2 ? GROUP_W'(GROUPS2 - 1)
                                         : GROUP_W'(GROUPS1 - 1));

    logic [ROWS-1:0]              grid_done;
    logic [ROWS-1:0][GROUP_W-1:0] grid_group, bias_group;
    logic [ROWS-1:0][31:0]        grid_total, grid_bias;

    // The bottom row finishes last, so it tells us the layer is complete.
    logic layer_done;
    assign layer_done = grid_done[ROWS-1] && grid_group[ROWS-1] == group;

    logic pick_start;
    assign pick_start = state == PICK;
    assign busy = state != IDLE;

    // ---------------------------------------------------------- controller
    always_ff @(posedge clk) begin
        if (rst) begin
            state  <= IDLE;
            layer2 <= 1'b0;
            step   <= '0;
            group  <= '0;
            waddr  <= '0;
        end else begin
            case (state)
                IDLE: if (start) begin
                    state  <= FEED;
                    layer2 <= 1'b0;
                    step   <= '0;
                    group  <= '0;
                    waddr  <= '0;
                end

                // Send one set of inputs and weights into the grid per cycle.
                FEED: begin
                    if (!(layer2 && last_step && last_group))
                        waddr <= waddr + 1'b1;
                    if (!last_step) begin
                        step <= step + 1'b1;
                    end else begin
                        step <= '0;
                        if (last_group) state <= DRAIN;
                        else            group <= group + 1'b1;
                    end
                end

                // Wait for the last sums to come out of the grid.
                DRAIN: if (layer_done) begin
                    group  <= '0;
                    layer2 <= 1'b1;
                    state  <= layer2 ? PICK : FEED;
                end

                PICK:      state <= WAIT_PICK;
                WAIT_PICK: if (done) state <= IDLE;
                default:   state <= IDLE;
            endcase
        end
    end

    // ------------------------------------------------------------ memories
    logic [ROWS-1:0][COLS-1:0][7:0] weights;
    logic [COLS-1:0][7:0]           pixels, hidden_word, hidden_q;

    rom #(.WIDTH(ROWS*COLS*8), .DEPTH(WGT_DEPTH), .FILE("grid_weights.mem"))
        u_weights (.clk, .addr(waddr), .data(weights));

    image_ram #(.WIDTH(COLS*8), .DEPTH(STEPS1)) u_image (
        .clk, .we(img_we), .waddr(img_addr), .wdata(img_data),
        .raddr(step), .rdata(pixels));

    // Layer 2 reads the layer 1 results with the same 2-cycle delay.
    always_ff @(posedge clk) begin
        for (int c = 0; c < COLS; c++)
            hidden_word[c] <= hidden[(int'(step) * COLS + c) % HIDDEN];
        hidden_q <= hidden_word;
    end

    (* ramstyle = "logic" *) logic [31:0] bias_mem [0:BIASES-1];
    initial $readmemh("grid_biases.mem", bias_mem);

    // ---------------------------------------------------------------- grid
    logic ctl_valid, ctl_first, ctl_last, ctl_layer2;
    logic [GROUP_W-1:0] ctl_group;
    delay #(.WIDTH(GROUP_W + 3), .N(2)) u_ctl (
        .clk,
        .d({step == 0, last_step, layer2, group}),
        .q({ctl_first, ctl_last, ctl_layer2, ctl_group}));

    logic [1:0] valid_line;
    always_ff @(posedge clk)
        if (rst) valid_line <= '0;
        else     valid_line <= {valid_line[0], state == FEED};
    assign ctl_valid = valid_line[1];

    systolic_grid #(.ROWS(ROWS), .COLS(COLS), .GROUP(GROUP_W)) u_grid (
        .clk, .rst,
        .valid(ctl_valid), .first(ctl_first), .last(ctl_last),
        .group(ctl_group),
        .x(ctl_layer2 ? hidden_q : pixels),
        .weights,
        .bias_group, .bias(grid_bias),
        .done(grid_done), .done_group(grid_group), .total(grid_total));

    // ------------------------------------------------------------- results
    genvar r, g;
    generate
        for (r = 0; r < ROWS; r++) begin : g_result
            assign grid_bias[r] = bias_mem[
                (layer2 ? HIDDEN : 0) + int'(bias_group[r]) * ROWS + r];

            logic [7:0] y;
            relu #(.SHIFT(SHIFT)) u_relu (.total(grid_total[r]), .y);

            // Neuron number n belongs to row n % ROWS, group n / ROWS.
            for (g = 0; g < GROUPS1; g++) begin : g_hidden
                always_ff @(posedge clk)
                    if (grid_done[r] && !layer2 && grid_group[r] == g)
                        hidden[g*ROWS + r] <= y;
            end
            for (g = 0; g < GROUPS2; g++) begin : g_score
                always_ff @(posedge clk)
                    if (grid_done[r] && layer2 && grid_group[r] == g)
                        totals[g*ROWS + r] <= grid_total[r];
            end
        end
    endgenerate

    argmax u_argmax (.clk, .rst, .start(pick_start),
                     .scores, .done, .digit);
endmodule
