// Drives one aether_cell from a command file and prints what it emits.
// Command lines (hex): 0 addr data  = configure
//                      1 port value hist = send one packet and wait
module tb;
    parameter HIST = 1;
    reg clk = 0; always #5 clk = ~clk;
    reg rst = 1, cfg_we = 0;
    reg [5:0] cfg_addr = 0; reg [19:0] cfg_data = 0;
    reg [3:0] in_valid = 0; reg [31:0] in_data = 0; reg [11:0] in_hist = 0;
    wire [3:0] in_ready, out_valid; wire [7:0] out_data; wire [2:0] out_hist;
    aether_cell #(.HIST(HIST)) dut (.clk(clk), .rst(rst), .cfg_we(cfg_we),
        .cfg_addr(cfg_addr), .cfg_data(cfg_data), .in_valid(in_valid),
        .in_ready(in_ready), .in_data(in_data), .in_hist(in_hist),
        .out_valid(out_valid), .out_ready(4'hF), .out_data(out_data),
        .out_hist(out_hist));
    integer f, n, kind, a, b, c;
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
            end else if (n == 4) begin
                in_valid = 4'd1 << a;
                in_data = b << (8 * a);
                in_hist = c << (3 * a);
                @(negedge clk); in_valid = 0;
                $display("OUT %h %h %h", out_valid, out_valid ? out_data : 8'h0,
                         out_valid ? out_hist : 3'h0);
                @(negedge clk);
            end
        end
        $finish;
    end
endmodule
