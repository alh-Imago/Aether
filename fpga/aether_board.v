// aether_board: a W x H grid of cells run from a UART.
// PAIR = 0: match cells (aether_cell, HIST=2). PAIR = 1: aether_pair_cell, with
// where-and-when rules and weighted links; identify then answers 'A' 'L' W H.
//
// Host to board (binary):
//   'I'                       identify  -> 'A' 'E' W H
//   'R'                       reset held bytes and traffic (rules stay) -> 'r'
//   'C' cell addr d2 d1 d0    write a cell's config (see aether_cell.v)
//   'P' cell port value       send a packet into any cell port, no history
//   'Q'                       -> 'q' once the grid is idle, 'b' if still busy
//   'D' limit shift           watchdog (WATCH=1, pair cells): flag a cell blocked for `limit`
//                             scanner laps (0 = off, 1..3), one visit per 2^shift clocks
//   'F'                       -> 'f' lo hi: one flag bit per cell (cell 0 = bit 0), any time
//   'X'                       forget the flags
//   'L' cell entry            -> 'l' strength lean passed-over, a learned link,
//                             once the grid is idle (lean as four bits)
// Traffic test (two on-chip packet sources, channel 0 and 1):
//   'G' ch cell port value period(2) count(2) edge
//                             set a source: one packet every `period` clocks,
//                             `count` of them; `edge` is where they should exit
//   'T'                       start both sources
//   'S'                       -> 's', then clocks(3) done0(3) done1(3)
//                             ok0(2) ok1(2) total(2), high byte first
// While a run is going, packets leaving the grid are counted, not reported.
// Board to host, whenever a packet leaves the grid:
//   'o' edge value history    edge: N 0..W-1, E W.., S W+H.., W 2W+H..
// cell = y * W + x.  Ports and history codes: 0=N 1=E 2=S 3=W, 4=none.
// A command left half sent for GAP clocks is thrown away.
module aether_board #(
    parameter W = 4, parameter H = 4, parameter DIV = 234,
    parameter BUSY_BITS = 24, parameter GAP = 2700000,
    parameter PAIR = 0, parameter WATCH = 0
) (
    input  wire       clk,
    input  wire       uart_rx,
    output wire       uart_tx,
    output wire [5:0] led_n
);
    localparam N = W * H;
    localparam EDGE = 2 * (W + H);

    reg [7:0] por = 8'd0;                     // power-on reset, no button
    wire por_done = &por;
    always @(posedge clk) if (!por_done) por <= por + 1'b1;

    wire [7:0] rb;
    wire       rbv, tbusy;
    reg  [7:0] tdata = 8'd0;
    reg        tsend = 1'b0;
    uart_rx #(.DIV(DIV)) urx (.clk(clk), .rx(uart_rx), .data(rb), .valid(rbv));
    uart_tx #(.DIV(DIV)) utx (.clk(clk), .data(tdata), .send(tsend),
                              .tx(uart_tx), .busy(tbusy));

    // ---- command parser -------------------------------------------------
    reg [7:0]  cmd = 0;
    reg [3:0]  need = 0;
    reg [71:0] args = 0;                      // last nine bytes, newest low
    reg [23:0] gap = 0;
    reg        do_cfg = 0, do_pkt = 0, do_rst = 0, do_id = 0, do_q = 0;
    reg        do_gen = 0, do_start = 0, do_stat = 0, do_peek = 0;
    reg        do_dog = 0, do_flags = 0, do_clearf = 0;
    wire [71:0] next_args = {args[63:0], rb};

    always @(posedge clk) begin
        do_cfg <= 0; do_pkt <= 0; do_rst <= 0; do_id <= 0; do_q <= 0;
        do_gen <= 0; do_start <= 0; do_stat <= 0; do_peek <= 0;
        do_dog <= 0; do_flags <= 0; do_clearf <= 0;
        if (rbv) begin
            gap <= 0;
            if (need == 0) begin
                cmd <= rb;
                case (rb)
                    "C": need <= 4'd5;
                    "P": need <= 4'd3;
                    "L": need <= 4'd2;
                    "D": need <= 4'd2;
                    "F": do_flags <= 1;
                    "X": do_clearf <= 1;
                    "G": need <= 4'd9;
                    "T": do_start <= 1;
                    "S": do_stat <= 1;
                    "R": do_rst <= 1;
                    "I": do_id <= 1;
                    "Q": do_q <= 1;
                    default: ;
                endcase
            end else begin
                args <= next_args;
                need <= need - 1'b1;
                if (need == 1) begin
                    if (cmd == "C") do_cfg <= 1;
                    if (cmd == "P") do_pkt <= 1;
                    if (cmd == "G") do_gen <= 1;
                    if (cmd == "L") do_peek <= 1;
                    if (cmd == "D") do_dog <= 1;
                end
            end
        end else if (need != 0) begin
            if (gap == GAP) need <= 0;
            else gap <= gap + 1'b1;
        end
    end

    wire        grid_rst = !por_done || do_rst;
    wire [7:0]  cfg_cell = args[39:32];
    wire [6:0]  cfg_addr = args[30:24];
    wire [21:0] cfg_data = args[21:0];

    // ---- injection: host packets (channel 0) and the two traffic sources ---
    reg        host_inj = 0;
    reg        running = 0;
    reg [7:0]  src_cell [0:1], src_value [0:1], src_edge [0:1];
    reg [1:0]  src_port [0:1];
    reg [15:0] period [0:1], count [0:1], todo [0:1], owed [0:1], timer [0:1];
    reg [15:0] ok [0:1];
    reg [23:0] done_at [0:1];
    reg [23:0] clocks = 0;
    reg [15:0] total = 0;

    wire [N-1:0] taken0, taken1;
    wire valid0 = host_inj || (running && owed[0] != 0);
    wire valid1 = running && owed[1] != 0;
    wire inj = valid0 || valid1;

    wire gsel = args[64];                     // 'G' channel
    integer s;

    always @(posedge clk) begin
        if (grid_rst) begin
            host_inj <= 0;
        end else if (do_pkt) begin
            host_inj <= 1;
            src_cell[0] <= args[23:16];
            src_port[0] <= args[9:8];
            src_value[0] <= args[7:0];
        end else if (|taken0) host_inj <= 0;

        if (do_gen) begin
            src_cell[gsel]  <= args[63:56];
            src_port[gsel]  <= args[49:48];
            src_value[gsel] <= args[47:40];
            period[gsel]    <= args[39:24];
            count[gsel]     <= args[23:8];
            src_edge[gsel]  <= args[7:0];
        end
    end

    wire [1:0] fire = {running && todo[1] != 0 && timer[1] == 0,
                       running && todo[0] != 0 && timer[0] == 0};
    wire [1:0] took = {valid1 && |taken1, running && owed[0] != 0 && |taken0};

    always @(posedge clk) begin
        if (grid_rst) begin
            running <= 0;
            for (s = 0; s < 2; s = s + 1) begin todo[s] <= 0; owed[s] <= 0; end
        end else if (do_start) begin
            running <= 1;
            for (s = 0; s < 2; s = s + 1) begin
                todo[s] <= count[s]; owed[s] <= 0; timer[s] <= 0;
                done_at[s] <= 0;
            end
        end else if (running) begin
            for (s = 0; s < 2; s = s + 1) begin
                if (fire[s]) begin
                    todo[s] <= todo[s] - 1'b1;
                    timer[s] <= period[s] - 1'b1;
                end else if (timer[s] != 0) timer[s] <= timer[s] - 1'b1;
                owed[s] <= owed[s] + fire[s] - took[s];
                if (took[s] && owed[s] == 1 && todo[s] == 0) done_at[s] <= clocks;
            end
            if (todo[0] == 0 && todo[1] == 0 && owed[0] == 0 && owed[1] == 0
                && !(|cell_busy)) running <= 0;
        end
    end

    // ---- grid -------------------------------------------------------------
    wire [3:0]  iv [0:N-1], ir [0:N-1], ov [0:N-1], ordy [0:N-1], here [0:N-1];
    wire [3:0]  here0 [0:N-1], here1 [0:N-1];
    wire [31:0] id [0:N-1];
    wire [11:0] ih [0:N-1];
    wire [7:0]  od [0:N-1];
    wire [2:0]  oh [0:N-1];
    wire [N-1:0] cell_busy, fade_busy, c_waiting, c_took;
    wire [10:0]  peek_of [0:N-1];
    reg          peek_pending = 0;
    reg  [7:0]   peek_cell = 0;
    reg  [4:0]   peek_addr = 0;
    wire         peeking;

    wire [EDGE-1:0]    edge_v;
    wire [EDGE*8-1:0]  edge_d;
    wire [EDGE*3-1:0]  edge_h;
    reg  [EDGE-1:0]    edge_take = 0;

    genvar x, y, p;
    generate
    for (y = 0; y < H; y = y + 1) begin : row
        for (x = 0; x < W; x = x + 1) begin : col
            localparam C = y * W + x;
            if (PAIR) begin : g_pair
                aether_pair_cell u (
                    .clk(clk), .rst(grid_rst),
                    .cfg_we(do_cfg && cfg_cell == C), .cfg_addr(cfg_addr),
                    .in_valid(iv[C]), .in_ready(ir[C]),
                    .in_data(id[C]), .in_hist(ih[C]),
                    .out_valid(ov[C]), .out_ready(ordy[C]),
                    .out_data(od[C]), .out_hist(oh[C]),
                    .busy(fade_busy[C]), .waiting(c_waiting[C]), .took(c_took[C]), .peek(peeking),
                    .peek_addr(peek_addr), .peek_data(peek_of[C]),
                    .cfg_data(cfg_data));
            end else begin : g_match
                aether_cell #(.HIST(2)) u (
                    .clk(clk), .rst(grid_rst),
                    .cfg_we(do_cfg && cfg_cell == C), .cfg_addr(cfg_addr[5:0]),
                    .in_valid(iv[C]), .in_ready(ir[C]),
                    .in_data(id[C]), .in_hist(ih[C]),
                    .out_valid(ov[C]), .out_ready(ordy[C]),
                    .out_data(od[C]), .out_hist(oh[C]),
                    .cfg_data(cfg_data[19:0]));
                assign fade_busy[C] = 1'b0;
                assign c_waiting[C] = 1'b0;
                assign c_took[C] = 1'b0;
                assign peek_of[C] = 11'd0;
            end
            assign cell_busy[C] = |ov[C] | fade_busy[C];
            for (p = 0; p < 4; p = p + 1) begin : inj_sel
                assign here0[C][p] = valid0 && src_cell[0] == C && src_port[0] == p;
                assign here1[C][p] = valid1 && src_cell[1] == C && src_port[1] == p;
                assign here[C][p] = here0[C][p] | here1[C][p];
            end
            assign taken0[C] = |(here0[C] & ir[C]);
            assign taken1[C] = |(here1[C] & ir[C]);

// Port p of this cell takes an injected packet first, otherwise the
// neighbour's opposite port q, otherwise nothing (edge E, output only).
`define PORT(p, q, there, D, E) \
    if (there) begin : l``p \
        assign iv[C][p] = here[C][p] | ov[D][q]; \
        assign id[C][p*8 +: 8] = here1[C][p] ? src_value[1] : \
                                here0[C][p] ? src_value[0] : od[D]; \
        assign ih[C][p*3 +: 3] = here[C][p] ? 3'd4 : oh[D]; \
        assign ordy[C][p] = ir[D][q] & ~here[D][q]; \
    end else begin : e``p \
        assign iv[C][p] = here[C][p]; \
        assign id[C][p*8 +: 8] = here1[C][p] ? src_value[1] : src_value[0]; \
        assign ih[C][p*3 +: 3] = 3'd4; \
        assign ordy[C][p] = running | edge_take[E]; \
        assign edge_v[E] = ov[C][p]; \
        assign edge_d[(E)*8 +: 8] = od[C]; \
        assign edge_h[(E)*3 +: 3] = oh[C]; \
    end

            `PORT(0, 2, y > 0,     C - W, x)
            `PORT(1, 3, x < W - 1, C + 1, W + y)
            `PORT(2, 0, y < H - 1, C + W, W + H + x)
            `PORT(3, 1, x > 0,     C - 1, 2 * W + H + y)
        end
    end
    endgenerate

    // ---- watchdog: one scanner for the whole grid (see aether_watch.v) ------
    wire [N-1:0] flags;
    reg  [1:0]   dog_limit = 0;
    reg  [3:0]   dog_shift = 0;
    reg          flags_pending = 0;
    generate if (WATCH && PAIR) begin : g_watch
        always @(posedge clk) if (do_dog) begin dog_limit <= args[9:8]; dog_shift <= args[3:0]; end
        aether_watch #(.N(N)) dog (.clk(clk), .rst(grid_rst), .waiting(c_waiting), .took(c_took),
                                   .limit(dog_limit), .shift(dog_shift), .clear(do_clearf), .flags(flags));
    end else begin : g_nowatch
        assign flags = {N{1'b0}};
    end endgenerate

    // ---- replies and grid outputs ----------------------------------------
    reg [7:0]  pick;
    reg        found;
    integer    i;
    always @* begin
        pick = 0; found = 0;
        for (i = EDGE - 1; i >= 0; i = i - 1)
            if (edge_v[i]) begin pick = i; found = 1; end
    end

    wire idle = !inj && !running && !do_start && !(|cell_busy) && !do_pkt;
    reg  rst_pending = 0, id_pending = 0, q_pending = 0;
    reg [BUSY_BITS-1:0] q_timer = 0;
    reg [127:0] buffer = 0;                   // next byte in the low 8 bits
    reg [4:0]  left = 0;
    reg        stat_pending = 0;
    assign peeking = peek_pending && idle;
    wire [10:0] peeked = peek_of[peek_cell];

    // Count what leaves the grid during a run.
    reg [4:0]  leaving;
    reg [1:0]  good;
    integer    j;
    always @* begin
        leaving = 0;
        for (j = 0; j < EDGE; j = j + 1) leaving = leaving + edge_v[j];
        good[0] = edge_v[src_edge[0]] && edge_d[src_edge[0]*8 +: 8] == src_value[0];
        good[1] = edge_v[src_edge[1]] && edge_d[src_edge[1]*8 +: 8] == src_value[1];
    end
    always @(posedge clk) begin
        if (do_start) begin
            clocks <= 0; total <= 0; ok[0] <= 0; ok[1] <= 0;
        end else if (running) begin
            clocks <= clocks + 1'b1;
            total <= total + leaving;
            ok[0] <= ok[0] + good[0];
            ok[1] <= ok[1] + good[1];
        end
    end

    always @(posedge clk) begin
        tsend <= 0;
        edge_take <= 0;
        if (do_rst) begin rst_pending <= 1; q_pending <= 0; end
        if (do_id) id_pending <= 1;
        if (do_flags) flags_pending <= 1;
        if (do_stat) stat_pending <= 1;
        if (do_peek) begin
            peek_pending <= 1;
            peek_cell <= args[15:8];
            peek_addr <= args[4:0];
        end
        if (do_rst) peek_pending <= 0;
        if (do_q) begin q_pending <= 1; q_timer <= 0; end
        else if (q_pending && !(&q_timer)) q_timer <= q_timer + 1'b1;

        if (left != 0) begin
            if (!tbusy && !tsend) begin
                tdata <= buffer[7:0];
                tsend <= 1;
                buffer <= {8'd0, buffer[127:8]};
                left <= left - 1'b1;
            end
        end else if (rst_pending) begin
            buffer <= "r"; left <= 1; rst_pending <= 0;
        end else if (id_pending) begin
            buffer <= {8'(H), 8'(W), PAIR ? 8'("L") : 8'("E"), 8'("A")}; left <= 5'd4; id_pending <= 0;
        end else if (flags_pending) begin
            buffer <= {flags[15:8], flags[7:0], "f"}; left <= 3; flags_pending <= 0;
        end else if (stat_pending) begin
            // reversed here because the low byte goes first
            buffer <= {total[7:0], total[15:8], ok[1][7:0], ok[1][15:8],
                       ok[0][7:0], ok[0][15:8],
                       done_at[1][7:0], done_at[1][15:8], done_at[1][23:16],
                       done_at[0][7:0], done_at[0][15:8], done_at[0][23:16],
                       clocks[7:0], clocks[15:8], clocks[23:16], "s"};
            left <= 16; stat_pending <= 0;
        end else if (found && edge_take == 0 && !grid_rst && !running) begin
            buffer <= {5'd0, edge_h[pick*3 +: 3], edge_d[pick*8 +: 8], pick, "o"};
            left <= 4;
            edge_take <= {{(EDGE-1){1'b0}}, 1'b1} << pick;
        end else if (peeking && edge_take == 0 && !found) begin
            buffer <= {4'd0, peeked[10:7], 4'd0, peeked[6:3], 5'd0, peeked[2:0], "l"};
            left <= 4; peek_pending <= 0;
        end else if (q_pending && !do_q && (idle && edge_take == 0)) begin
            buffer <= "q"; left <= 1; q_pending <= 0;
        end else if (q_pending && !do_q && &q_timer) begin
            buffer <= "b"; left <= 1; q_pending <= 0;
        end
    end

    // LEDs (active low): heartbeat, grid busy, waiting injection.
    reg [24:0] beat = 0;
    always @(posedge clk) beat <= beat + 1'b1;
    assign led_n = ~{2'b00, running, inj, |cell_busy, beat[24]};
endmodule
