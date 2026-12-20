// ReLU: negative totals become 0. Then shift right and cap at 127, so the
// result fits in 8 bits again for layer 2.
module relu #(
    parameter int SHIFT = 10
) (
    input  logic signed [31:0] total,
    output logic        [7:0]  y
);
    logic [31:0] shifted;
    assign shifted = total >>> SHIFT;

    assign y = (total < 0)     ? 8'd0   :
               (shifted > 127) ? 8'd127 : shifted[7:0];
endmodule
