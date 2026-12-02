`timescale 1ns/1ps
// Real io_tile and control-cell RTL; the combinational mesh route is a wire.
module tb_ack_timeline;
  reg clk=0, rst_n=0, run=0, scl=1;
  reg [39:0] io_cfg=0;
  reg [343:0] cfg=0;
  wire [3:0] events, out;
  always #5 clk=~clk;
  io_tile io(.clk(clk), .run(run), .pins({7'b0,scl}), .cfg(io_cfg), .out(events), .host_ev(4'b0));
  mesh_logic #(.ACTOR(2)) control(.clk(clk), .rst_n(rst_n), .run(run), .cfg(cfg),
    .in({7'b0,events[0]}), .hw(1'b0), .hdata(4'b0), .hmask(4'b0), .loc(out));
  integer n;
  initial begin
    // Event 0: falling edge of pin 0. State 0 -> 1 on input 0.
    io_cfg[4:3]=2; cfg[343]=1; cfg[3:0]=1; cfg[5:4]=1;
    // Output 0: constant high in state 0 and low in state 1.
    cfg[51:48]=1; cfg[67:64]=0;
    repeat (2) @(negedge clk); rst_n=1; run=1;
    repeat (6) @(negedge clk);
    if (out[0] !== 1) $fatal(1,"initial output not released");
    scl=0;
    for (n=1; n<=5; n=n+1) begin
      @(posedge clk); #1;
      if (out[0] !== (n < 5)) $fatal(1,"unexpected output at sampling edge %0d",n);
      @(negedge clk);
    end
    $display("PASS pin edge to registered control output: five sampling edges");
    $finish;
  end
endmodule
