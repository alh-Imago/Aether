// Talks to aether_board over its real UART pins, with a fast bit rate.
// Command file lines (hex): "0 byte" send it, "1 00" wait for 'q', 'b' or 'r'
// as a reply tag, "2 00" wait for the four identify bytes, "3 00" pause.
module tb;
    parameter PAIR = 0;
    parameter WATCH = 0;
    localparam DIV = 8;
    reg clk = 0; always #5 clk = ~clk;
    reg rx = 1;
    wire tx; wire [5:0] led_n;
    aether_board #(.DIV(DIV), .BUSY_BITS(14), .GAP(2000), .PAIR(PAIR), .WATCH(WATCH)) dut (
        .clk(clk), .uart_rx(rx), .uart_tx(tx), .led_n(led_n));

    wire [7:0] got; wire gotv;
    uart_rx #(.DIV(DIV)) mon (.clk(clk), .rx(tx), .data(got), .valid(gotv));

    integer count = 0, skip = 0, done = 0;
    always @(posedge clk) if (gotv) begin
        $display("RX %h", got);
        count = count + 1;
        if (skip != 0) skip = skip - 1;          // inside an 'o' record
        else if (got == "o") skip = 3;
        else if (got == "s") skip = 15;
        else if (got == "l") begin skip = 3; done = done + 1; end
        else if (got == "f") begin skip = 2; done = done + 1; end
        else if (got == "q" || got == "b" || got == "r") done = done + 1;
    end

    task send(input [7:0] b);
        integer i;
        begin
            rx = 0; repeat (DIV) @(posedge clk);
            for (i = 0; i < 8; i = i + 1) begin
                rx = b[i]; repeat (DIV) @(posedge clk);
            end
            rx = 1; repeat (2 * DIV) @(posedge clk);
        end
    endtask

    integer f, n, kind, value, waited = 0, want = 0;
    reg [1023:0] path;
    initial begin
        if (!$value$plusargs("cmds=%s", path)) $finish;
        f = $fopen(path, "r");
        repeat (400) @(posedge clk);
        while (!$feof(f)) begin
            n = $fscanf(f, "%h %h\n", kind, value);
            if (n == 2 && kind == 0) send(value);
            else if (n == 2 && kind == 1) begin
                want = want + 1;
                wait (done >= want);
            end else if (n == 2 && kind == 2) wait (count >= 4);
            else if (n == 2) repeat (4000) @(posedge clk);
        end
        repeat (400) @(posedge clk);
        $finish;
    end
    initial begin #160000000 $display("TIMEOUT"); $finish; end
endmodule
