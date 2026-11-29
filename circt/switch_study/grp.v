// A 2x2 group switch (shared-switch study): NL locals, NS sinks (each a
// (2+NL+NIN):1 selector over {0,1,locals,incoming wires}), SIDES x T
// outgoing wires (each over {0, locals, wires entering from other sides}).
module grp #(parameter NL=16, NS=24, SIDES=3, T=3)(
  input wire [NL-1:0] loc, input wire [SIDES*T-1:0] win,
  input wire [NS*6-1:0] scfg, input wire [SIDES*T*5-1:0] wcfg,
  output wire [NS-1:0] sink, output wire [SIDES*T-1:0] wout);
  localparam NIN=SIDES*T;
  wire [1+1+NL+NIN-1:0] sall = {win, loc, 1'b1, 1'b0};
  genvar k, s, t;
  for(k=0;k<NS;k=k+1) begin: sk
    wire [5:0] c = scfg[6*k+:6];
    assign sink[k] = c < 2+NL+NIN ? sall[c] : 1'b0;
  end
  for(s=0;s<SIDES;s=s+1) begin: sd
    // other sides' incoming wires
    wire [NIN-T-1:0] other;
    if(s==0) assign other = win[NIN-1:T];
    else if(s==SIDES-1) assign other = win[NIN-T-1:0];
    else assign other = {win[NIN-1:(s+1)*T], win[s*T-1:0]};
    wire [1+NL+NIN-T-1:0] wall = {other, loc, 1'b0};
    for(t=0;t<T;t=t+1) begin: tr
      wire [4:0] c = wcfg[5*(s*T+t)+:5];
      assign wout[s*T+t] = c < 1+NL+NIN-T ? wall[c] : 1'b0;
    end
  end
endmodule
