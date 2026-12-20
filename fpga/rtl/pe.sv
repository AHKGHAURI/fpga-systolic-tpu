// One processing element: multiply a pixel by a weight and add the result to
// the sum coming from the left. Pixels move down, sums move right.
module pe (
    input  logic               clk,
    input  logic signed [7:0]  x_in,
    input  logic signed [7:0]  weight,
    input  logic signed [23:0] sum_in,
    output logic signed [7:0]  x_out,
    output logic signed [23:0] sum_out
);
    logic signed [15:0] product;
    assign product = x_in * weight;

    always_ff @(posedge clk) begin
        x_out   <= x_in;
        sum_out <= sum_in + 24'(product);
    end
endmodule
