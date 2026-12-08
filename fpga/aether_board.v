// aether_board: a W x H grid of match cells (HIST=2) run from a UART.
//
// Host to board (binary):
//   'I'                       identify  -> 'A' 'E' W H
//   'R'                       reset held bytes and traffic (rules stay) -> 'r'
//   'C' cell addr d2 d1 d0    write a cell's config (see aether_cell.v)
//   'P' cell port value       send a packet into any cell port, no history
//   'Q'                       -> 'q' once the grid is idle, 'b' if still busy
// Board to host, whenever a packet leaves the grid:
//   'o' edge value history    edge: N 0..W-1, E W.., S W+H.., W 2W+H..
// cell = y * W + x.  Ports and history codes: 0=N 1=E 2=S 3=W, 4=none.
// A command left half sent for GAP clocks is thrown away.
module aether_board #(
    parameter W = 4, parameter H = 4, parameter DIV = 234,
    parameter BUSY_BITS = 24, parameter GAP = 2700000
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
    reg [2:0]  need = 0;
    reg [39:0] args = 0;                      // last five bytes, newest low
    reg [23:0] gap = 0;
    reg        do_cfg = 0, do_pkt = 0, do_rst = 0, do_id = 0, do_q = 0;
    wire [39:0] next_args = {args[31:0], rb};

    always @(posedge clk) begin
        do_cfg <= 0; do_pkt <= 0; do_rst <= 0; do_id <= 0; do_q <= 0;
        if (rbv) begin
            gap <= 0;
            if (need == 0) begin
                cmd <= rb;
                case (rb)
                    "C": need <= 3'd5;
                    "P": need <= 3'd3;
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
                end
            end
        end else if (need != 0) begin
            if (gap == GAP) need <= 0;
            else gap <= gap + 1'b1;
        end
    end

    wire        grid_rst = !por_done || do_rst;
    wire [7:0]  cfg_cell = args[39:32];
    wire [5:0]  cfg_addr = args[29:24];
    wire [19:0] cfg_data = args[19:0];

    // ---- injection: one packet waiting to be taken -----------------------
    reg       inj = 0;
    reg [7:0] inj_cell = 0, inj_value = 0;
    reg [1:0] inj_port = 0;
    wire [N-1:0] inj_taken;

    always @(posedge clk) begin
        if (grid_rst) inj <= 0;
        else if (do_pkt) begin
            inj <= 1;
            inj_cell <= args[23:16];
            inj_port <= args[9:8];
            inj_value <= args[7:0];
        end else if (|inj_taken) inj <= 0;
    end

    // ---- grid -------------------------------------------------------------
    wire [3:0]  iv [0:N-1], ir [0:N-1], ov [0:N-1], ordy [0:N-1], here [0:N-1];
    wire [31:0] id [0:N-1];
    wire [11:0] ih [0:N-1];
    wire [7:0]  od [0:N-1];
    wire [2:0]  oh [0:N-1];
    wire [N-1:0] cell_busy;

    wire [EDGE-1:0]    edge_v;
    wire [EDGE*8-1:0]  edge_d;
    wire [EDGE*3-1:0]  edge_h;
    reg  [EDGE-1:0]    edge_take = 0;

    genvar x, y, p;
    generate
    for (y = 0; y < H; y = y + 1) begin : row
        for (x = 0; x < W; x = x + 1) begin : col
            localparam C = y * W + x;
            aether_cell #(.HIST(2)) u (
                .clk(clk), .rst(grid_rst),
                .cfg_we(do_cfg && cfg_cell == C),
                .cfg_addr(cfg_addr), .cfg_data(cfg_data),
                .in_valid(iv[C]), .in_ready(ir[C]),
                .in_data(id[C]), .in_hist(ih[C]),
                .out_valid(ov[C]), .out_ready(ordy[C]),
                .out_data(od[C]), .out_hist(oh[C]));
            assign cell_busy[C] = |ov[C];
            for (p = 0; p < 4; p = p + 1) begin : inj_sel
                assign here[C][p] = inj && inj_cell == C && inj_port == p;
            end
            assign inj_taken[C] = |(here[C] & ir[C]);

// Port p of this cell takes an injected packet first, otherwise the
// neighbour's opposite port q, otherwise nothing (edge E, output only).
`define PORT(p, q, there, D, E) \
    if (there) begin : l``p \
        assign iv[C][p] = here[C][p] | ov[D][q]; \
        assign id[C][p*8 +: 8] = here[C][p] ? inj_value : od[D]; \
        assign ih[C][p*3 +: 3] = here[C][p] ? 3'd4 : oh[D]; \
        assign ordy[C][p] = ir[D][q] & ~here[D][q]; \
    end else begin : e``p \
        assign iv[C][p] = here[C][p]; \
        assign id[C][p*8 +: 8] = inj_value; \
        assign ih[C][p*3 +: 3] = 3'd4; \
        assign ordy[C][p] = edge_take[E]; \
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

    // ---- replies and grid outputs ----------------------------------------
    reg [7:0]  pick;
    reg        found;
    integer    i;
    always @* begin
        pick = 0; found = 0;
        for (i = EDGE - 1; i >= 0; i = i - 1)
            if (edge_v[i]) begin pick = i; found = 1; end
    end

    wire idle = !inj && !(|cell_busy) && !do_pkt;
    reg  rst_pending = 0, id_pending = 0, q_pending = 0;
    reg [BUSY_BITS-1:0] q_timer = 0;
    reg [31:0] buffer = 0;                    // next byte in the low 8 bits
    reg [2:0]  left = 0;

    always @(posedge clk) begin
        tsend <= 0;
        edge_take <= 0;
        if (do_rst) begin rst_pending <= 1; q_pending <= 0; end
        if (do_id) id_pending <= 1;
        if (do_q) begin q_pending <= 1; q_timer <= 0; end
        else if (q_pending && !(&q_timer)) q_timer <= q_timer + 1'b1;

        if (left != 0) begin
            if (!tbusy && !tsend) begin
                tdata <= buffer[7:0];
                tsend <= 1;
                buffer <= {8'd0, buffer[31:8]};
                left <= left - 1'b1;
            end
        end else if (rst_pending) begin
            buffer <= "r"; left <= 1; rst_pending <= 0;
        end else if (id_pending) begin
            buffer <= {8'(H), 8'(W), "E", "A"}; left <= 4; id_pending <= 0;
        end else if (found && edge_take == 0 && !grid_rst) begin
            buffer <= {5'd0, edge_h[pick*3 +: 3], edge_d[pick*8 +: 8], pick, "o"};
            left <= 4;
            edge_take <= {{(EDGE-1){1'b0}}, 1'b1} << pick;
        end else if (q_pending && !do_q && (idle && edge_take == 0)) begin
            buffer <= "q"; left <= 1; q_pending <= 0;
        end else if (q_pending && !do_q && &q_timer) begin
            buffer <= "b"; left <= 1; q_pending <= 0;
        end
    end

    // LEDs (active low): heartbeat, grid busy, waiting injection.
    reg [24:0] beat = 0;
    always @(posedge clk) beat <= beat + 1'b1;
    assign led_n = ~{3'b000, inj, |cell_busy, beat[24]};
endmodule
