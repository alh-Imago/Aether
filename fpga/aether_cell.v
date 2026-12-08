// aether_cell: one cell, parallel links (serial transport is not costed here).
//
// HIST = 0  no history: one rule per input port (4 rules)
// HIST = 1  full table: one rule per port and history code (32 slots, 20 used)
// HIST = 2  match: two rules per port; rule 1 if the history equals that
//           port's match code, otherwise rule 0 (8 rules + 4 x 3-bit codes)
//
// Ports and history codes: 0=N 1=E 2=S 3=W, 4=no history (START).
// Lowest port number first. A cell takes a new packet only when its output
// register is empty, so "ready" never depends on a neighbour's "ready" in the
// same clock (that would be a combinational loop across the grid). The price is
// at most one packet every two clocks. There is no other buffering: cells
// sending into each other in a ring can deadlock.
//
// Rule word, 20 bits:
//   [19]    valid
//   [18:16] op     0 pass 1 add 2 sub 3 and 4 or 5 xor 6 ge
//   [15]    use held byte as the operand instead of k
//   [14:11] out    one bit per output port
//   [10:9]  store  0 none 1 incoming 2 result 3 k
//   [8]     keep   1 = pass the arriving history on, 0 = write own port
//   [7:0]   k
//
// Config: cfg_addr[5]=0 writes a rule; address is port (HIST 0),
// {port, hist} (HIST 1) or {port, which} (HIST 2).
// cfg_addr[5]=1 writes the match code of port cfg_addr[1:0] (HIST 2).
module aether_cell #(parameter HIST = 1) (
    input  wire        clk,
    input  wire        rst,
    input  wire        cfg_we,
    input  wire [5:0]  cfg_addr,
    input  wire [19:0] cfg_data,
    input  wire [3:0]  in_valid,
    output wire [3:0]  in_ready,
    input  wire [31:0] in_data,
    input  wire [11:0] in_hist,
    output reg  [3:0]  out_valid,
    input  wire [3:0]  out_ready,
    output reg  [7:0]  out_data,
    output wire [2:0]  out_hist
);
    // Fixed-order arbiter.
    wire       any  = |in_valid;
    wire [1:0] port = in_valid[0] ? 2'd0 : in_valid[1] ? 2'd1 :
                      in_valid[2] ? 2'd2 : 2'd3;
    // Output register is free once every target has taken the last packet.
    wire       free = out_valid == 4'd0;
    wire       take = any && free;
    assign in_ready = take ? (4'd1 << port) : 4'd0;

    wire [7:0] value = in_data[port*8 +: 8];
    wire [19:0] rule;

    generate
    if (HIST == 0) begin : g_none
        reg [19:0] table_q [0:3];
        always @(posedge clk)
            if (cfg_we && !cfg_addr[5]) table_q[cfg_addr[1:0]] <= cfg_data;
        assign rule = table_q[port];
        assign out_hist = 3'd0;
    end else begin : g_hist
        wire [2:0] hist = in_hist[port*3 +: 3];
        reg  [2:0] hist_q;
        assign out_hist = hist_q;
        always @(posedge clk)
            if (take) hist_q <= rule[8] ? hist : {1'b0, port};
        if (HIST == 1) begin : g_full
            reg [19:0] table_q [0:31];
            always @(posedge clk)
                if (cfg_we && !cfg_addr[5]) table_q[cfg_addr[4:0]] <= cfg_data;
            assign rule = table_q[{port, hist}];
        end else begin : g_match
            reg [19:0] table_q [0:7];
            reg [2:0]  match_q [0:3];
            always @(posedge clk) begin
                if (cfg_we && !cfg_addr[5]) table_q[cfg_addr[2:0]] <= cfg_data;
                if (cfg_we &&  cfg_addr[5]) match_q[cfg_addr[1:0]] <= cfg_data[2:0];
            end
            assign rule = table_q[{port, hist == match_q[port]}];
        end
    end
    endgenerate

    wire       r_valid = rule[19];
    wire [2:0] r_op    = rule[18:16];
    wire [3:0] r_out   = rule[14:11];
    wire [1:0] r_store = rule[10:9];
    wire [7:0] r_k     = rule[7:0];

    reg  [7:0] held;
    wire [7:0] operand = rule[15] ? held : r_k;

    reg [7:0] result;
    always @* begin
        case (r_op)
            3'd1:    result = value + operand;
            3'd2:    result = value - operand;
            3'd3:    result = value & operand;
            3'd4:    result = value | operand;
            3'd5:    result = value ^ operand;
            default: result = value;          // pass, ge
        endcase
    end
    wire blocked = (r_op == 3'd6) && (value < operand);
    wire send    = r_valid && !blocked;

    always @(posedge clk) begin
        if (rst) begin
            out_valid <= 4'd0;
            held      <= 8'd0;
        end else begin
            out_valid <= out_valid & ~out_ready;
            if (take) begin
                out_valid <= send ? r_out : 4'd0;
                if (r_valid) begin
                    case (r_store)
                        2'd1: held <= value;
                        2'd2: if (!blocked) held <= result;
                        2'd3: held <= r_k;
                        default: ;
                    endcase
                end
            end
        end
        if (take) out_data <= result;
    end
endmodule
