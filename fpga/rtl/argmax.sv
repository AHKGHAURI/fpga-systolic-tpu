// Looks through the 10 scores, one per cycle, and keeps the highest.
// On a tie the lower digit wins, the same as in tpu_model.py.
module argmax (
    input  logic             clk,
    input  logic             rst,
    input  logic             start,
    input  logic [9:0][31:0] scores,
    output logic             done,
    output logic [3:0]       digit
);
    logic               busy;
    logic [3:0]         i;
    logic signed [31:0] best, score;
    assign score = scores[i];

    always_ff @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin
            busy <= 1'b0;
        end else if (start) begin
            busy <= 1'b1;
            i    <= 4'd0;
        end else if (busy) begin
            if (i == 0 || score > best) begin
                best  <= score;
                digit <= i;
            end
            if (i == 9) begin
                busy <= 1'b0;
                done <= 1'b1;
            end else begin
                i <= i + 4'd1;
            end
        end
    end
endmodule
