// Receives pictures from the laptop over the USB-Blaster cable and sends the
// results back, using Intel's Virtual JTAG block.
//
// Virtual IR 1: picture in.  Bits arrive lowest first:
//               16-bit marker, 8-bit picture number, then the 784 pixels
// Virtual IR 2: result out, lowest bit first (layout in digit_tpu_top.sv)
//
// The board's ARM processor sits before the FPGA on the JTAG chain and adds a
// bit in front of the data, so we look for the marker instead of counting
// bits from the start.
module jtag_link
    import tpu_config::*;
#(
    parameter int RESULT_BITS = 392
) (
    input  logic                   clk,
    input  logic                   rst,
    output logic                   word_valid,   // 1-cycle pulse per word
    output logic [IMG_AW-1:0]      word_addr,
    output logic [COLS*8-1:0]      word_data,
    output logic [7:0]             word_id,      // picture number
    input  logic [7:0]             result_id,    // changes with the result
    input  logic [RESULT_BITS-1:0] result        // bits 23:16 are replaced
);
    localparam logic [15:0] MARKER = 16'hA5C3;
    localparam logic [1:0]  IR_IMAGE = 2'd1;
    localparam int          W = COLS * 8;

    logic       tck, tdi, tdo, cdr, sdr;
    logic [1:0] ir;
    sld_virtual_jtag #(
        .sld_auto_instance_index("NO"), .sld_instance_index(0), .sld_ir_width(2)
    ) u_vjtag (
        .tck(tck), .tdi(tdi), .tdo(tdo), .ir_in(ir), .ir_out(2'b00),
        .virtual_state_cdr(cdr), .virtual_state_sdr(sdr));

    // ------------------------------------------- picture in (cable's clock)
    typedef enum logic [1:0] {FIND, NUMBER, PIXELS, FULL} state_t;
    state_t                 state = FIND;
    logic [W-1:0]           bits;
    logic [15:0]            seen;
    logic [$clog2(W)-1:0]   count;
    logic [IMG_AW-1:0]      addr;
    logic                   flip = 1'b0;         // changes for each new word

    always_ff @(posedge tck) begin
        if (cdr) begin
            state <= FIND;
            seen  <= '0;
        end else if (sdr && ir == IR_IMAGE) begin
            seen  <= {tdi, seen[15:1]};
            bits  <= {tdi, bits[W-1:1]};
            count <= count + 1'b1;
            case (state)
                FIND: if ({tdi, seen[15:1]} == MARKER) begin
                    state <= NUMBER;
                    count <= '0;
                end
                NUMBER: if (count == 7) begin
                    word_id <= {tdi, seen[15:9]};
                    state   <= PIXELS;
                    count   <= '0;
                    addr    <= '0;
                end
                PIXELS: if (int'(count) == W - 1) begin
                    word_data <= {tdi, bits[W-1:1]};
                    word_addr <= addr;
                    flip      <= !flip;
                    count     <= '0;
                    addr      <= addr + 1'b1;
                    if (int'(addr) == STEPS1 - 1) state <= FULL;
                end
                FULL: ;
            endcase
        end
    end

    // A finished word stays still while the next one arrives, so only "flip"
    // has to be passed carefully into the 50 MHz clock.
    (* altera_attribute = "-name SYNCHRONIZER_IDENTIFICATION FORCED" *)
    logic [2:0] flip_sync = '0;
    always_ff @(posedge clk) begin
        flip_sync  <= {flip_sync[1:0], flip};
        word_valid <= !rst && flip_sync[2] != flip_sync[1];
    end

    // ------------------------------------------------------------ result out
    // The number passes through two registers, so when the laptop sees the new
    // number, the rest of the result is already settled.
    logic [7:0]             id_a, id_b;
    logic [RESULT_BITS-1:0] out;
    always_ff @(posedge tck) begin
        id_a <= result_id;
        id_b <= id_a;
        if (cdr)      out <= {result[RESULT_BITS-1:24], id_b, result[15:0]};
        else if (sdr) out <= {1'b0, out[RESULT_BITS-1:1]};
    end
    assign tdo = out[0];
endmodule
