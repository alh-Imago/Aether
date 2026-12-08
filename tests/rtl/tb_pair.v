// Drives one aether_pair_cell from a command file and prints what it emits.
// Command lines (hex): 0 addr data  = configure
//                      1 port value hist = offer one packet for one clock
//                      2 0 0 0 = reset
//                      3 entry 0 0 = print a learned link
module tb;
    reg clk = 0; always #5 clk = ~clk;
    reg rst = 1, cfg_we = 0;
    reg [6:0] cfg_addr = 0; reg [21:0] cfg_data = 0;
    reg [3:0] in_valid = 0; reg [31:0] in_data = 0; reg [11:0] in_hist = 0;
    reg peek = 0; reg [4:0] peek_addr = 0;
    wire busy; wire [10:0] peek_data;
    wire [3:0] in_ready, out_valid; wire [7:0] out_data; wire [2:0] out_hist;
    aether_pair_cell dut (.clk(clk), .rst(rst), .cfg_we(cfg_we),
        .cfg_addr(cfg_addr), .cfg_data(cfg_data), .in_valid(in_valid),
        .in_ready(in_ready), .in_data(in_data), .in_hist(in_hist),
        .out_valid(out_valid), .out_ready(4'hF), .out_data(out_data),
        .out_hist(out_hist), .busy(busy), .peek(peek), .peek_addr(peek_addr),
        .peek_data(peek_data));
    integer f, n, kind, a, b, c;
    reg taken;
    reg [1023:0] path;
    initial begin
        if (!$value$plusargs("cmds=%s", path)) $finish;
        f = $fopen(path, "r");
        repeat (2) @(negedge clk);
        rst = 0;
        while (!$feof(f)) begin
            n = $fscanf(f, "%h %h %h %h\n", kind, a, b, c);
            if (n == 4 && kind == 0) begin
                cfg_we = 1; cfg_addr = a; cfg_data = b;
                @(negedge clk); cfg_we = 0;
            end else if (n == 4 && kind == 2) begin
                rst = 1; @(negedge clk); rst = 0;
            end else if (n == 4 && kind == 3) begin
                while (busy) @(negedge clk);
                peek = 1; peek_addr = a;
                #1 $display("ST %h %h %h %h", peek_addr, peek_data[2:0],
                            peek_data[6:3], peek_data[10:7]);
                @(negedge clk); peek = 0;
            end else if (n == 4) begin
                while (busy) @(negedge clk);
                in_valid = 4'd1 << a;
                in_data = b << (8 * a);
                in_hist = c << (3 * a);
                #1 taken = in_ready[a];
                @(negedge clk); in_valid = 0;
                if (!taken) $display("WAIT");
                else $display("OUT %h %h %h", out_valid, out_valid ? out_data : 8'h0,
                              out_valid ? out_hist : 3'h0);
                @(negedge clk);
            end
        end
        $finish;
    end
endmodule
