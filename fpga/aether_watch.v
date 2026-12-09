// aether_watch: the scanner watchdog. One scanner visits one cell every 2^SHIFT clocks, round and
// round. The cells do not time anything: each only says "a value is waiting for me and I am not
// taking it" (waiting) and pulses `took` when it takes an arrival. Here:
//   progress[c]  set when cell c takes data, cleared when the scanner looks at it
//   strikes[c]   visits in a row that found c waiting with no data taken since the last look
// At LIMIT strikes the cell's flag is set (until the host clears it) and stays raised; any visit that
// does not add a strike clears the strikes, so the cell can raise another flag later.
// limit 0 = off. LIMIT is in laps, as in the simulator (sim/grid.py, scan=True).
module aether_watch #(
    parameter N = 16
) (
    input  wire         clk,
    input  wire         rst,
    input  wire [N-1:0] waiting,
    input  wire [N-1:0] took,
    input  wire [1:0]   limit,       // laps a cell may stay blocked, 0 = off
    input  wire [3:0]   shift,       // one visit every 2^shift clocks (0 to 15)
    input  wire         clear,       // host: forget the flags
    output reg  [N-1:0] flags = {N{1'b0}}
);
    localparam PB = (N <= 2) ? 1 : $clog2(N);
    reg [PB-1:0]  ptr = 0;
    reg [14:0]    div = 15'd0;
    reg [N-1:0]   progress = {N{1'b0}};
    reg [2*N-1:0] strikes = {2*N{1'b0}};

    wire visit = (div & ((15'd1 << shift) - 15'd1)) == 15'd0;
    wire [1:0] s_now = strikes[ptr*2 +: 2];
    wire       bad   = waiting[ptr] && !progress[ptr];
    wire [1:0] s_next = bad ? (s_now == 2'd3 ? 2'd3 : s_now + 2'd1) : 2'd0;

    always @(posedge clk) begin
        div <= div + 15'd1;
        progress <= progress | took;
        if (rst) begin
            ptr <= 0; progress <= {N{1'b0}}; strikes <= {2*N{1'b0}};
            flags <= {N{1'b0}};
        end else begin
            if (clear) flags <= {N{1'b0}};
            if (visit) begin
                ptr <= (ptr == N - 1) ? {PB{1'b0}} : ptr + 1'b1;
                strikes[ptr*2 +: 2] <= s_next;
                progress[ptr] <= took[ptr];
                if (limit != 2'd0 && bad && s_next == limit && s_now != limit) flags[ptr] <= 1'b1;
            end
        end
    end
endmodule
