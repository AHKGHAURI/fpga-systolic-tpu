// Holds the current image, COLS pixels per word. Read data arrives 2 cycles
// after the address.
module image_ram #(
    parameter int WIDTH = 64,
    parameter int DEPTH = 98
) (
    input  logic                     clk,
    input  logic                     we,
    input  logic [$clog2(DEPTH)-1:0] waddr,
    input  logic [WIDTH-1:0]         wdata,
    input  logic [$clog2(DEPTH)-1:0] raddr,
    output logic [WIDTH-1:0]         rdata
);
    (* ramstyle = "M10K, no_rw_check" *) logic [WIDTH-1:0] mem [0:DEPTH-1];
    logic [WIDTH-1:0] stage;

    always_ff @(posedge clk) begin
        if (we) mem[waddr] <= wdata;
        stage <= mem[raddr];
        rdata <= stage;
    end
endmodule
