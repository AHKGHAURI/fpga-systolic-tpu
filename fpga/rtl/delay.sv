// Delays a value by N clock cycles (N = 0 is just a wire).
module delay #(
    parameter int WIDTH = 8,
    parameter int N     = 1
) (
    input  logic             clk,
    input  logic [WIDTH-1:0] d,
    output logic [WIDTH-1:0] q
);
    generate
        if (N == 0) begin : g_wire
            assign q = d;
        end else begin : g_regs
            logic [N*WIDTH-1:0] line;
            if (N == 1) begin : g_one
                always_ff @(posedge clk) line <= d;
            end else begin : g_many
                always_ff @(posedge clk) line <= {line[(N-1)*WIDTH-1:0], d};
            end
            assign q = line[N*WIDTH-1 -: WIDTH];
        end
    endgenerate
endmodule
