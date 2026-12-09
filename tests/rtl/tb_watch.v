`timescale 1ns/1ps
module tb;
  reg clk = 0; always #5 clk = ~clk;
  reg rst = 1, clear = 0;
  reg [3:0] waiting = 0, took = 0;
  reg [1:0] limit = 2; reg [3:0] shift = 0;
  wire [3:0] flags;
  aether_watch #(.N(4)) dut (.clk(clk), .rst(rst), .waiting(waiting), .took(took), .limit(limit), .shift(shift), .clear(clear), .flags(flags));
  integer fails = 0;
  task check(input [3:0] want, input [127:0] what);
    if (flags !== want) begin fails = fails + 1; $display("FAIL %0s: flags %b want %b", what, flags, want); end
  endtask
  initial begin
    repeat (3) @(posedge clk); rst <= 0;
    // cell 2 is blocked and takes nothing: flagged after 2 laps (8 visits at shift 0 = 8 clocks) plus
    waiting <= 4'b0100;
    repeat (6) @(posedge clk); check(4'b0000, "not yet");
    repeat (8) @(posedge clk); check(4'b0100, "blocked 2 laps");
    // host clears; still blocked: stays flagged only after the strikes build again? strikes stay at limit, so no new edge
    clear <= 1; @(posedge clk); clear <= 0; repeat (12) @(posedge clk); check(4'b0000, "cleared stays clear while still blocked");
    // data taken resets: cell 1 blocked but takes data every clock
    waiting <= 4'b0010; took <= 4'b0010; repeat (30) @(posedge clk); check(4'b0000, "busy cell never flagged");
    // stop taking: flags after laps
    took <= 0; repeat (20) @(posedge clk); check(4'b0010, "flag once data stops");
    // off
    rst <= 1; @(posedge clk); rst <= 0; limit <= 0; waiting <= 4'b1111; repeat (60) @(posedge clk); check(4'b0000, "off");
    // slower scan: shift 3 = visit every 8 clocks, a lap 32 clocks
    rst <= 1; @(posedge clk); rst <= 0; limit <= 3; shift <= 4'd3; waiting <= 4'b0001; repeat (20) @(posedge clk); check(4'b0000, "slow: not yet");
    repeat (80) @(posedge clk); check(4'b0001, "slow: flagged");
    if (fails == 0) $display("ALL PASS"); else $display("%0d FAILED", fails);
    $finish;
  end
endmodule
