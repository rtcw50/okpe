`default_nettype none

module tt_host_bridge (
    input  wire        clk,
    input  wire        rst_n,

    // Tiny Tapeout RP2040 Host Pins
    input  wire [7:0]  ui_in,
    output wire [7:0]  uo_out,

    // OKPE Core Memory & Control Bus
    output logic       host_we,
    output logic [6:0] host_addr,
    output logic [7:0] host_wdata,
    input  wire [7:0]  host_rdata,

    output logic       pe_start,
    output logic       pe_reconfig,
    output logic       pe_abort,

    input  wire        pe_ready,
    input  wire        pe_busy,
    input  wire        pe_done,
    input  wire        tx_buf_half,
    input  wire        rx_buf_half,
    input  wire        tx_half_strobe,
    input  wire        rx_half_strobe
);

    // -------------------------------------------------------------------------
    // 2-Stage Input Synchronizer + Toggle-Strobe Edge Detector on ui_in[5]
    // -------------------------------------------------------------------------
    logic [7:0] ui_sync0, ui_sync1;
    logic       stb_prev;

    wire [1:0]  mode       = ui_sync1[7:6];
    wire        stb_level  = ui_sync1[5];
    wire [4:0]  payload    = ui_sync1[4:0];
    wire        stb_toggle = (stb_level ^ stb_prev);

    // Bridge Working Registers
    logic [3:0] hi_nib;
    logic       pe_done_sticky;
    logic       tx_half_sticky;
    logic       rx_half_sticky;
    logic       addr_inc_pending;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ui_sync0         <= 8'h00;
            ui_sync1         <= 8'h00;
            stb_prev         <= 1'b0;
            host_addr        <= 7'h00;
            hi_nib           <= 4'h0;
            host_we          <= 1'b0;
            host_wdata       <= 8'h00;
            pe_start         <= 1'b0;
            pe_reconfig      <= 1'b0;
            pe_abort         <= 1'b0;
            pe_done_sticky   <= 1'b0;
            tx_half_sticky   <= 1'b0;
            rx_half_sticky   <= 1'b0;
            addr_inc_pending <= 1'b0;
        end else begin
            ui_sync0    <= ui_in;
            ui_sync1    <= ui_sync0;
            stb_prev    <= stb_level;

            // Default 1-cycle strobes
            host_we     <= 1'b0;
            pe_start    <= 1'b0;
            pe_reconfig <= 1'b0;
            pe_abort    <= 1'b0;

            // Capture sticky status flags from OKPE core
            if (pe_done)        pe_done_sticky <= 1'b1;
            if (tx_half_strobe) tx_half_sticky <= 1'b1;
            if (rx_half_strobe) rx_half_sticky <= 1'b1;

            // Complete deferred auto-increment after RAM write commit
            if (addr_inc_pending) begin
                host_addr        <= host_addr + 7'd1;
                addr_inc_pending <= 1'b0;
            end

            // Execute command on every toggle edge of ui_in[5] (HOST_STB)
            if (stb_toggle) begin
                case (mode)
                    2'b00: begin // CMD_CTRL
                        if (payload[4] == 1'b1) begin
                            // 1_aaaa: Fine 4-bit offset within current 16-byte block
                            host_addr[3:0] <= payload[3:0];
                        end else begin
                            case (payload[3:0])
                                4'b0000: host_addr <= 7'h00; // DESC_RAM base (0x00)
                                4'b0001: host_addr <= 7'h20; // DESC_RAM upper (0x20)
                                4'b0010: host_addr <= 7'h40; // TX_BUF base (0x40)
                                4'b0011: host_addr <= 7'h60; // RX_BUF base (0x60)
                                4'b0100: begin               // START (fast start if booted)
                                    pe_start       <= 1'b1;
                                    pe_reconfig    <= 1'b0;
                                    pe_done_sticky <= 1'b0;
                                end
                                4'b0101: begin               // ABORT
                                    pe_abort       <= 1'b1;
                                end
                                4'b0110: begin               // START + RECONFIG (force BOOT)
                                    pe_start       <= 1'b1;
                                    pe_reconfig    <= 1'b1;
                                    pe_done_sticky <= 1'b0;
                                end
                                4'b0111: begin               // Clear sticky status flags
                                    pe_done_sticky <= 1'b0;
                                    tx_half_sticky <= 1'b0;
                                    rx_half_sticky <= 1'b0;
                                end
                                4'b1000: host_addr[4] <= 1'b0;  // lower half, offset 0..15
                                4'b1001: host_addr[4] <= 1'b1;  // upper half, offset 16..31                               
                                default: ;
                            endcase
                        end
                    end

                    2'b01: begin // WR_HI_NIB: Latch upper nibble [7:4]
                        hi_nib <= payload[3:0];
                    end

                    2'b10: begin // WR_LO_COMMIT: Write {hi_nib, payload[3:0]} to RAM[host_addr] & auto-inc
                        host_we          <= 1'b1;
                        host_wdata       <= {hi_nib, payload[3:0]};
                        addr_inc_pending <= 1'b1;
                        if (host_addr[6:5] == 2'b10) begin
                            tx_half_sticky <= 1'b0;
                        end
                    end

                    2'b11: begin // RD_MUX: If reading RAM (payload[0] == 1), auto-increment host_addr
                        if (payload[0]) begin
                            host_addr      <= host_addr + 7'd1;
                            rx_half_sticky <= 1'b0;
                        end
                    end
                endcase
            end
        end
    end

    // -------------------------------------------------------------------------
    // Output Multiplexer on uo_out[7:0]
    //   When ui_in[7:6] == 2'b11 and ui_in[0] == 1'b1: Output RAM[host_addr]
    //   Otherwise: Output live status register
    // -------------------------------------------------------------------------
    wire rd_ram_sel = (ui_sync1[7:6] == 2'b11) && (ui_sync1[0] == 1'b1);

    wire [7:0] status_byte = {
        stb_level,       // uo_out[7]: host_ack (echoes synchronized HOST_STB)
        rx_half_sticky,  // uo_out[6]: sticky RX ping-pong half-buffer strobe
        tx_half_sticky,  // uo_out[5]: sticky TX ping-pong half-buffer strobe
        rx_buf_half,     // uo_out[4]: current RX_PTR[4]
        tx_buf_half,     // uo_out[3]: current TX_PTR[4]
        pe_done_sticky,  // uo_out[2]: sticky completion flag
        pe_busy,         // uo_out[1]: 1 when engine is running
        pe_ready         // uo_out[0]: 1 when preamble booted and ready
    };

    assign uo_out = rd_ram_sel ? host_rdata : status_byte;

endmodule
