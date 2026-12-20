// Counts finished images and shows how many there were in the last second,
// as 6 decimal digits (the display needs decimal).
module speed_meter #(
    parameter int CLOCK_HZ = 50_000_000
) (
    input  logic            clk,
    input  logic            on,
    input  logic            tick,      // one image finished
    output logic            valid,     // a full second has been measured
    output logic [5:0][3:0] rate
);
    logic [$clog2(CLOCK_HZ)-1:0] timer;
    logic [5:0][3:0]             count, plus_one;

    always_comb begin
        automatic logic carry = 1'b1;
        for (int i = 0; i < 6; i++) begin
            plus_one[i] = !carry ? count[i]
                        : count[i] == 4'd9 ? 4'd0 : count[i] + 4'd1;
            carry = carry && count[i] == 4'd9;
        end
    end

    always_ff @(posedge clk) begin
        if (!on) begin
            timer <= '0;
            count <= '0;
            valid <= 1'b0;
            rate  <= '0;
        end else if (int'(timer) == CLOCK_HZ - 1) begin
            timer <= '0;
            valid <= 1'b1;
            rate  <= tick ? plus_one : count;
            count <= '0;
        end else begin
            timer <= timer + 1'b1;
            if (tick) count <= plus_one;
        end
    end
endmodule
