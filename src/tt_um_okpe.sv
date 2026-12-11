`default_nettype none

module tt_um_rtcw50_okpe (
    input  wire [7:0] ui_in,    // Dedicated inputs (from RP2040 Host)
    output wire [7:0] uo_out,   // Dedicated outputs (to RP2040 Host)
    input  wire [7:0] uio_in,   // IOs: Input path (OKPE GPIO0..7 In)
    output wire [7:0] uio_out,  // IOs: Output path (OKPE GPIO0..7 Out)
    output wire [7:0] uio_oe,   // IOs: Enable path (1=Drive, 0=Hi-Z)
    input  wire       ena,      // Always 1 when the design is powered
    input  wire       clk,      // System clock
    input  wire       rst_n     // Active-low reset
);

    // Internal Host Memory & Control Bus between tt_host_bridge and okpe_core
    wire       host_we;
    wire [6:0] host_addr;
    wire [7:0] host_wdata;
    wire [7:0] host_rdata;

    wire       pe_start;
    wire       pe_reconfig;
    wire       pe_abort;

    wire       pe_ready;
    wire       pe_busy;
    wire       pe_done;
    wire       tx_buf_half;
    wire       rx_buf_half;
    wire       tx_half_strobe;
    wire       rx_half_strobe;

    tt_host_bridge u_bridge (
        .clk            (clk),
        .rst_n          (rst_n),
        .ui_in          (ui_in),
        .uo_out         (uo_out),
        .host_we        (host_we),
        .host_addr      (host_addr),
        .host_wdata     (host_wdata),
        .host_rdata     (host_rdata),
        .pe_start       (pe_start),
        .pe_reconfig    (pe_reconfig),
        .pe_abort       (pe_abort),
        .pe_ready       (pe_ready),
        .pe_busy        (pe_busy),
        .pe_done        (pe_done),
        .tx_buf_half    (tx_buf_half),
        .rx_buf_half    (rx_buf_half),
        .tx_half_strobe (tx_half_strobe),
        .rx_half_strobe (rx_half_strobe)
    );

    okpe_core u_core (
        .clk            (clk),
        .rst_n          (rst_n),
        .host_we        (host_we),
        .host_addr      (host_addr),
        .host_wdata     (host_wdata),
        .host_rdata     (host_rdata),
        .pe_start       (pe_start),
        .pe_reconfig    (pe_reconfig),
        .pe_abort       (pe_abort),
        .pe_ready       (pe_ready),
        .pe_busy        (pe_busy),
        .pe_done        (pe_done),
        .tx_buf_half    (tx_buf_half),
        .rx_buf_half    (rx_buf_half),
        .tx_half_strobe (tx_half_strobe),
        .rx_half_strobe (rx_half_strobe),
        .gpio_in        (uio_in),
        .gpio_out       (uio_out),
        .gpio_oe        (uio_oe)
    );

    // Prevent unused signal warnings
    wire _unused = &{ena, 1'b0};

endmodule
