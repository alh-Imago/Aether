// aether_pair_cell: one cell with where-and-when rules.
//
// The rule table is addressed {first side, second side}: 0=N 1=E 2=S 3=W.
//   diagonal     a one-input side on its own        (4 entries)
//   off-diagonal first then second, a pair          (12 entries)
// Four more entries (table 16..19) hold the history-matched rule of a one-input
// side: used instead of the diagonal if the history equals its match code.
//
// A paired side belongs to group 0 or 1. All sides of a group pair with each
// other, so at any moment only one side of a group can be waiting: two queues
// are enough, 8 values each. An arrival from another side of the group takes
// the oldest value; otherwise it joins the queue. A full queue is not accepted:
// the sender waits (the simulator waits too; set "drop" there to see the old behaviour). Sides of one group that wait
// on each other for ever, or rings of cells, can deadlock.
//
// Rule word, 22 bits:
//   [21]    turn   rotate the outputs by the sign of the result:
//                  positive clockwise, negative anticlockwise, zero not at all
//   [20]    swap   pair: compute "second op first"
//   [19]    valid
//   [18:16] op     0 pass 1 add 2 sub 3 and 4 or 5 xor 6 ge
//   [15]    use held byte as the operand instead of k   (one-input rules)
//   [14:11] out    one bit per output side, N is bit 0
//   [10:9]  store  0 none 1 incoming 2 result 3 k
//   [8]     keep   1 = pass the arriving history on, 0 = write own side
//   [7:0]   k
//
// Config: cfg_addr 0..19 rule table, 32..35 match code of side cfg_addr[1:0],
// 36 pairing: data[3:0] = side is paired, data[7:4] = its group,
// 64..83 weighted link of table entry cfg_addr[4:0]: data[2:0] = strength
// needed to steer (0 = not a linked rule), data[6:3] = fade (0 = never).
// Writing it also forgets what that entry had learned.
//
// Weighted links (same rules as sim/grid.py): each entry holds strength 0..7,
// lean -8..7 and a count of how often it has been passed over. Using the entry
// raises strength, moves the lean by the sign of the result, and clears the
// count. From the strength needed, the sign of the lean turns the outputs.
// Fading is done one entry per clock after a rule fires (20 clocks), only in
// cells that have a fading rule; the cell takes nothing meanwhile (busy).
// rst keeps what was learned, and lets a fade already running finish.
//
// A packet is taken only when the output register is empty and no fade is
// running. peek reads one entry's {passed over, lean, strength}; only use it
// while nothing is arriving.
module aether_pair_cell (
    input  wire        clk,
    input  wire        rst,
    input  wire        cfg_we,
    input  wire [6:0]  cfg_addr,
    input  wire [21:0] cfg_data,
    input  wire [3:0]  in_valid,
    output wire [3:0]  in_ready,
    input  wire [31:0] in_data,
    input  wire [11:0] in_hist,
    output reg  [3:0]  out_valid,
    input  wire [3:0]  out_ready,
    output reg  [7:0]  out_data,
    output reg  [2:0]  out_hist,
    output wire        busy,
    output wire        waiting,    // a value is offered and this cell is not taking it
    output wire        took,       // pulses when an arrival is taken
    input  wire        peek,
    input  wire [4:0]  peek_addr,
    output wire [10:0] peek_data
);
    reg [21:0] table_q [0:31];
    reg [2:0]  match_q [0:3];
    reg [3:0]  paired_q = 4'd0, group_q = 4'd0;
    always @(posedge clk) begin
        if (cfg_we && cfg_addr[6:5] == 2'b00) table_q[cfg_addr[4:0]] <= cfg_data;
        if (cfg_we && cfg_addr[6:5] == 2'b01 && !cfg_addr[2]) match_q[cfg_addr[1:0]] <= cfg_data[2:0];
        if (cfg_we && cfg_addr[6:5] == 2'b01 &&  cfg_addr[2]) begin
            paired_q <= cfg_data[3:0];
            group_q  <= cfg_data[7:4];
        end
    end

    // ---- weighted links ---------------------------------------------------
    wire       cfg_link = cfg_we && cfg_addr[6:5] == 2'b10;
    reg [6:0]  param_q [0:31];                 // {fade, strength needed}
    reg [10:0] state_q [0:31];                 // {passed over, lean, strength}
    reg [19:0] fading_q = 20'd0;               // which entries can fade
    integer e;
    initial for (e = 0; e < 32; e = e + 1) begin
        param_q[e] = 7'd0;
        state_q[e] = 11'd0;
    end
    always @(posedge clk) begin
        if (cfg_link) param_q[cfg_addr[4:0]] <= cfg_data[6:0];
        for (e = 0; e < 20; e = e + 1)
            if (cfg_link && cfg_addr[4:0] == e) fading_q[e] <= cfg_data[6:3] != 0;
    end

    reg       sweeping = 1'b0;
    reg [4:0] sweep_q = 5'd0, used_q = 5'd0;
    assign busy = sweeping;

    // ---- the two queues, sharing one small memory ----------------------
    reg [7:0] queue_q [0:15];                  // {group, position}
    reg [2:0] wr_q [0:1], rd_q [0:1];
    reg [3:0] count_q [0:1];
    reg [1:0] side_q [0:1];                    // whose values are waiting

    // Which arrivals can be taken, and which of them would find a partner.
    wire [3:0] partner, full;
    genvar p;
    generate
    for (p = 0; p < 4; p = p + 1) begin : g_side
        wire g = group_q[p];
        assign partner[p] = paired_q[p] && count_q[g] != 0 && side_q[g] != p;
        assign full[p]    = paired_q[p] && !partner[p] && count_q[g] == 4'd8;
    end
    endgenerate

    // Fixed-order arbiter, skipping sides that must wait.
    wire [3:0] ready_in = in_valid & ~full;
    wire       any  = |ready_in;
    wire [1:0] port = ready_in[0] ? 2'd0 : ready_in[1] ? 2'd1 :
                      ready_in[2] ? 2'd2 : 2'd3;
    wire       free = out_valid == 4'd0;
    wire       take = any && free && !sweeping;
    assign in_ready = take ? (4'd1 << port) : 4'd0;
    assign waiting = (|in_valid) && !take;
    assign took    = take;

    wire [7:0] value = in_data[port*8 +: 8];
    wire [2:0] hist  = in_hist[port*3 +: 3];
    wire       grp   = group_q[port];
    wire       join_ = paired_q[port] && partner[port];
    wire       push  = paired_q[port] && !partner[port];
    wire [7:0] first = queue_q[{grp, rd_q[grp]}];

    wire       matched = hist == match_q[port];
    wire [4:0] address = join_ ? {1'b0, side_q[grp], port} :
                         matched ? {3'b100, port} : {1'b0, port, port};
    wire [21:0] rule = table_q[address];

    wire       r_turn  = rule[21];
    wire       r_swap  = rule[20];
    wire       r_valid = rule[19] && !push;
    wire [2:0] r_op    = rule[18:16];
    wire [3:0] r_out   = rule[14:11];
    wire [1:0] r_store = rule[10:9];
    wire [7:0] r_k     = rule[7:0];

    reg  [7:0] held;
    wire [7:0] a = (join_ && !r_swap) ? first : value;
    wire [7:0] b = join_ ? (r_swap ? first : value) : (rule[15] ? held : r_k);

    reg [7:0] result;
    always @* begin
        case (r_op)
            3'd1:    result = a + b;
            3'd2:    result = a - b;
            3'd3:    result = a & b;
            3'd4:    result = a | b;
            3'd5:    result = a ^ b;
            default: result = a;               // pass, ge
        endcase
    end
    wire blocked = (r_op == 3'd6) && (a < b);
    wire send    = r_valid && !blocked;

    // The entry being looked at: the one firing, being faded, or being read.
    wire [4:0]  look    = peek ? peek_addr : sweeping ? sweep_q : address;
    wire [10:0] state   = state_q[look];
    wire [6:0]  param   = param_q[look];
    assign peek_data = state;
    wire [2:0]  strength = state[2:0];
    wire [3:0]  lean     = state[6:3];
    wire [3:0]  passed   = state[10:7];
    wire [2:0]  needed   = param[2:0];
    wire [3:0]  fade     = param[6:3];

    // after firing
    wire       up   = !blocked && result != 8'd0 && !result[7];
    wire       down = !blocked && result[7];
    wire [2:0] stronger = strength == 3'd7 ? 3'd7 : strength + 3'd1;
    wire [3:0] leaning  = (up && lean != 4'b0111) ? lean + 4'd1 :
                          (down && lean != 4'b1000) ? lean - 4'd1 : lean;
    wire       linked = needed != 3'd0;
    wire       steers = stronger >= needed;
    wire       clockwise = linked ? steers && !leaning[3] && leaning != 4'd0 : r_turn && up;
    wire       anti      = linked ? steers && leaning[3] : r_turn && down;

    // while fading
    wire       passes  = sweeping && sweep_q != used_q && fade != 4'd0 && strength != 3'd0;
    wire       weaken  = {1'b0, passed} + 5'd1 >= {1'b0, fade};
    wire [10:0] faded  = !weaken ? {passed + 4'd1, lean, strength} :
                         strength == 3'd1 ? 11'd0 : {4'd0, lean, strength - 3'd1};

    wire        fire  = take && r_valid && !rst;
    wire        learn = fire && linked;
    wire        state_we = cfg_link || learn || passes;
    wire [4:0]  state_at = cfg_link ? cfg_addr[4:0] : look;
    wire [10:0] state_in = cfg_link ? 11'd0 :
                           sweeping ? faded : {4'd0, leaning, stronger};
    always @(posedge clk) begin
        if (state_we) state_q[state_at] <= state_in;
        // a fade under way finishes even if rst arrives
        if (fire && fading_q != 20'd0) begin
            sweeping <= 1'b1;
            sweep_q  <= 5'd0;
            used_q   <= address;
        end else if (sweeping) begin
            sweep_q <= sweep_q + 5'd1;
            if (sweep_q == 5'd19) sweeping <= 1'b0;
        end
    end

    // N E S W is clockwise, so turning is a rotate of the four output bits.
    wire [3:0] turned = clockwise ? {r_out[2:0], r_out[3]} :
                        anti ? {r_out[0], r_out[3:1]} : r_out;

    always @(posedge clk) begin
        if (rst) begin
            out_valid <= 4'd0;
            held      <= 8'd0;
            wr_q[0] <= 0; wr_q[1] <= 0; rd_q[0] <= 0; rd_q[1] <= 0;
            count_q[0] <= 0; count_q[1] <= 0;
        end else begin
            out_valid <= out_valid & ~out_ready;
            if (take) begin
                out_valid <= send ? turned : 4'd0;
                if (r_valid) begin
                    case (r_store)
                        2'd1: held <= value;
                        2'd2: if (!blocked) held <= result;
                        2'd3: held <= r_k;
                        default: ;
                    endcase
                end
                if (push) begin
                    wr_q[grp]    <= wr_q[grp] + 1'b1;
                    count_q[grp] <= count_q[grp] + 1'b1;
                    side_q[grp]  <= port;
                end
                if (join_) begin
                    rd_q[grp]    <= rd_q[grp] + 1'b1;
                    count_q[grp] <= count_q[grp] - 1'b1;
                end
            end
        end
        if (take && push && !rst) queue_q[{grp, wr_q[grp]}] <= value;
        if (take) begin
            out_data <= result;
            out_hist <= rule[8] ? hist : {1'b0, port};
        end
    end
endmodule
