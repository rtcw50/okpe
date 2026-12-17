`default_nettype none
`timescale 1ns / 1ps

module tb (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       ena,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,

    // Testbench BFM pin control & monitoring (mirrors okpe_sim.py ext_drive & ext_pullup)
    input  wire [7:0] ext_drive_en,
    input  wire [7:0] ext_drive_val,
    input  wire [7:0] ext_pullup,
    output wire [7:0] resolved_gpio,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe
);

    logic [7:0] uio_in;

    // Resolve physical pad levels from chip driver (uio_oe/uio_out), BFM driver, and pull-ups
    always_comb begin
        integer p;
        for (int p = 0; p < 8; p++) begin
            if ((uio_oe[p] && !uio_out[p]) || (ext_drive_en[p] && !ext_drive_val[p])) begin
                // Active low drive (Open-Drain 0 or Push-Pull 0) wins
                uio_in[p] = 1'b0;
            end else if ((uio_oe[p] && uio_out[p]) || (ext_drive_en[p] && ext_drive_val[p])) begin
                // Active high drive
                uio_in[p] = 1'b1;
            end else if (ext_pullup[p]) begin
                // External pull-up resistor
                uio_in[p] = 1'b1;
            end else begin
                // Default floating level in 2-state Verilator
                uio_in[p] = 1'b0;
            end
        end
    end

    assign resolved_gpio = uio_in;

    tt_um_rtcw50_okpe dut (
        .ui_in   (ui_in),
        .uo_out  (uo_out),
        .uio_in  (uio_in),
        .uio_out (uio_out),
        .uio_oe  (uio_oe),
        .ena     (ena),
        .clk     (clk),
        .rst_n   (rst_n)
    );

`ifdef GL_TEST 
initial begin
    $dumpfile("dump.vcd");
    $dumpvars(0, tb);
end
`endif
endmodule
