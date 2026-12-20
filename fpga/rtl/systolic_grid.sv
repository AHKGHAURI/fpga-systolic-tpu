// ROWS x COLS grid of processing elements.
//
//              x[0]   x[1]   x[2] ...      COLS inputs enter per cycle
//               |      |      |
//   row 0:  0->[PE]-->[PE]-->[PE]--> + --> total of neuron 0
//               |      |      |
//   row 1:  0->[PE]-->[PE]-->[PE]--> + --> total of neuron 1
//
// Each row is one neuron. All inputs arrive together, so they are delayed
// ("skewed") here to meet the sums as they travel through the grid.
module systolic_grid #(
    parameter int ROWS  = 8,
    parameter int COLS  = 8,
    parameter int GROUP = 4      // width of the group number
) (
    input  logic                           clk,
    input  logic                           rst,
    input  logic                           valid,   // inputs are real
    input  logic                           first,   // first step of a group
    input  logic                           last,    // last step of a group
    input  logic [GROUP-1:0]               group,   // which set of neurons
    input  logic [COLS-1:0][7:0]           x,
    input  logic [ROWS-1:0][COLS-1:0][7:0] weights,
    output logic [ROWS-1:0][GROUP-1:0]     bias_group,
    input  logic [ROWS-1:0][31:0]          bias,
    output logic [ROWS-1:0]                done,    // total[r] is ready
    output logic [ROWS-1:0][GROUP-1:0]     done_group,
    output logic [ROWS-1:0][31:0]          total
);
    logic [ROWS:0][COLS-1:0][7:0]    x_wire;    // between rows
    logic [ROWS-1:0][COLS:0][23:0]   sum_wire;  // between columns

    genvar r, c;
    generate
        for (c = 0; c < COLS; c++) begin : g_skew
            delay #(.WIDTH(8), .N(c)) u_x (.clk, .d(x[c]), .q(x_wire[0][c]));
        end

        for (r = 0; r < ROWS; r++) begin : g_row
            assign sum_wire[r][0] = '0;

            for (c = 0; c < COLS; c++) begin : g_col
                logic [7:0] w;
                delay #(.WIDTH(8), .N(r + c)) u_w (
                    .clk, .d(weights[r][c]), .q(w));
                pe u_pe (
                    .clk,
                    .x_in   (x_wire[r][c]),
                    .weight (w),
                    .sum_in (sum_wire[r][c]),
                    .x_out  (x_wire[r+1][c]),
                    .sum_out(sum_wire[r][c+1]));
            end

            // The control signals reach the end of the row with its sum.
            logic             v, f, l;
            logic [GROUP-1:0] g;
            delay #(.WIDTH(GROUP + 2), .N(r + COLS)) u_ctl (
                .clk, .d({first, last, group}), .q({f, l, g}));

            logic [r+COLS-1:0] v_line;       // valid needs a reset
            always_ff @(posedge clk)
                if (rst) v_line <= '0;
                else     v_line <= (r + COLS)'({v_line, valid});
            assign v = v_line[r+COLS-1];

            assign bias_group[r] = g;

            // Add up the row over many steps, starting from the bias.
            logic signed [31:0] step_sum;
            assign step_sum = 32'(signed'(sum_wire[r][COLS]));

            always_ff @(posedge clk) begin
                done[r] <= v && l && !rst;
                if (v) begin
                    total[r]      <= (f ? bias[r] : total[r]) + step_sum;
                    done_group[r] <= g;
                end
            end
        end
    endgenerate
endmodule
