// Read-only memory filled from a .mem file. Data arrives 2 cycles after addr.
module rom #(
    parameter int WIDTH = 8,
    parameter int DEPTH = 16,
    parameter     FILE  = ""
) (
    input  logic                     clk,
    input  logic [$clog2(DEPTH)-1:0] addr,
    output logic [WIDTH-1:0]         data
);
    (* ramstyle = "M10K" *) logic [WIDTH-1:0] mem [0:DEPTH-1];
    logic [WIDTH-1:0] stage;

    initial $readmemh(FILE, mem);

    always_ff @(posedge clk) begin
        stage <= mem[addr];
        data  <= stage;
    end
endmodule
