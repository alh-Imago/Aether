// A W x H grid with a small harness, for place-and-route figures only.
// Everything is fed from one serial pin and folded onto one output pin, so the
// tools cannot remove any cell as constant or unused.
module aether_grid #(parameter HIST = 1, parameter W = 4, parameter H = 4) (
    input  wire clk,
    input  wire si,
    output reg  led
);
    localparam N = W * H;
    localparam EDGE = 2 * (W + H);
    // Harness shift register: config word, then one packet per edge port.
    localparam SR = 1 + 8 + 6 + 20 + EDGE * 13 + 1;
    reg [SR-1:0] sr;
    always @(posedge clk) sr <= {sr[SR-2:0], si};
    wire        rst      = sr[0];
    wire        cfg_we   = sr[1];
    wire [7:0]  cfg_cell = sr[9:2];
    wire [5:0]  cfg_addr = sr[15:10];
    wire [19:0] cfg_data = sr[35:16];

    wire [3:0]  iv [0:N-1], ir [0:N-1], ov [0:N-1], ordy [0:N-1];
    wire [31:0] id [0:N-1];
    wire [11:0] ih [0:N-1];
    wire [7:0]  od [0:N-1];
    wire [2:0]  oh [0:N-1];
    wire [EDGE*12-1:0] edge_out;

    genvar x, y;
    generate
    for (y = 0; y < H; y = y + 1) begin : row
        for (x = 0; x < W; x = x + 1) begin : col
            localparam C = y * W + x;
            aether_cell #(.HIST(HIST)) u (
                .clk(clk), .rst(rst),
                .cfg_we(cfg_we && cfg_cell == C),
                .cfg_addr(cfg_addr), .cfg_data(cfg_data),
                .in_valid(iv[C]), .in_ready(ir[C]),
                .in_data(id[C]), .in_hist(ih[C]),
                .out_valid(ov[C]), .out_ready(ordy[C]),
                .out_data(od[C]), .out_hist(oh[C]));

// Port p of this cell: either wired to the neighbour's opposite port, or an
// edge port fed from the shift register (E = edge port number).
`define LINK(p, q, there, D, E) \
    if (there) begin : l``p \
        assign iv[C][p] = ov[D][q]; \
        assign id[C][p*8 +: 8] = od[D]; \
        assign ih[C][p*3 +: 3] = oh[D]; \
        assign ordy[C][p] = ir[D][q]; \
    end else begin : e``p \
        assign iv[C][p] = sr[36 + (E)*13]; \
        assign id[C][p*8 +: 8] = sr[37 + (E)*13 +: 8]; \
        assign ih[C][p*3 +: 3] = sr[45 + (E)*13 +: 3]; \
        assign ordy[C][p] = sr[48 + (E)*13]; \
        assign edge_out[(E)*12 +: 12] = {ov[C][p], od[C], oh[C]}; \
    end

            `LINK(0, 2, y > 0,     C - W, x)
            `LINK(1, 3, x < W - 1, C + 1, W + y)
            `LINK(2, 0, y < H - 1, C + W, W + H + x)
            `LINK(3, 1, x > 0,     C - 1, 2 * W + H + y)
        end
    end
    endgenerate

    // Registered fold of every edge output, in two stages.
    reg [11:0] fold;
    integer i;
    reg [11:0] acc;
    always @* begin
        acc = 12'd0;
        for (i = 0; i < EDGE; i = i + 1) acc = acc ^ edge_out[i*12 +: 12];
    end
    always @(posedge clk) begin
        fold <= acc;
        led  <= ^fold;
    end
endmodule
