`default_nettype none

module okpe_core (
    input  wire        clk,
    input  wire        rst_n,

    // Host Memory & Control Interface
    input  wire        host_we,
    input  wire [6:0]  host_addr,
    input  wire [7:0]  host_wdata,
    output wire [7:0]  host_rdata,

    input  wire        pe_start,
    input  wire        pe_reconfig,   // 1 = force STATE_BOOT on pe_start
    input  wire        pe_abort,

    output wire        pe_ready,
    output wire        pe_busy,
    output logic       pe_done,
    output logic       tx_buf_half,
    output logic       rx_buf_half,
    output logic       tx_half_strobe,
    output logic       rx_half_strobe,

    // 8 Physical GPIO Pads (maps 1:1 to Tiny Tapeout uio[7:0])
    input  wire [7:0]  gpio_in,
    output logic [7:0] gpio_out,
    output logic [7:0] gpio_oe
);

    // -------------------------------------------------------------------------
    // FSM States
    // -------------------------------------------------------------------------
    typedef enum logic [1:0] {
        STATE_IDLE  = 2'd0,
        STATE_BOOT  = 2'd1,
        STATE_FETCH = 2'd2,
        STATE_RUN   = 2'd3
    } state_t;

    // -------------------------------------------------------------------------
    // Three Dedicated 1R1W Memory Entities (No async reset -> zero tiehi cells)
    //   1. desc_ram : 32 x 16-bit (split into lo/hi bytes for 8-bit host writes)
    //   2. tx_buf   : 32 x 8-bit  (Host Write, Engine Read)
    //   3. rx_buf   : 32 x 8-bit  (Engine Write, Host Read)
    // -------------------------------------------------------------------------
    logic [7:0] desc_ram_lo [0:31];
    logic [7:0] desc_ram_hi [0:31];
    logic [7:0] tx_buf      [0:31];
    logic [7:0] rx_buf      [0:31];

    // Host Read Port: Only needs to read RX_BUF (0x60..0x7F)
    assign host_rdata = rx_buf[host_addr[4:0]];

    // -------------------------------------------------------------------------
    // Registers (Matching okpe_sim.py 1-to-1)
    // -------------------------------------------------------------------------
    state_t      state;
    logic [1:0]  boot_idx;
    logic        booted;

    logic [15:0] cfg_clk;
    logic [15:0] cfg_pins;
    logic [15:0] cfg_pinmux;
    logic [15:0] cfg_rsvd;

    // Decoded PINMUX fields
    logic [2:0]  pin_cs_n;
    logic [2:0]  pin_sclk;
    logic [2:0]  pin_data0;
    logic        cpol;
    logic        cpha;
    logic        shift_msb;

    // Sequencer & Datapath Working Registers
    logic [4:0]  cur_pc;
    logic [4:0]  seg_pc;
    logic [15:0] cur_seg;
    logic [7:0]  tick_cnt;
    logic [3:0]  bit_cnt;
    logic [7:0]  tx_sr;
    logic [7:0]  rx_sr;
    logic [7:0]  tx_hold;
    logic        tx_hold_valid;
    logic        tx_prefetch_pend; // Schedules 1-port TX_HOLD prefetch on next cycle
    logic [7:0]  rx_hold;
    logic [4:0]  tx_ptr;
    logic [4:0]  rx_ptr;
    logic [3:0]  loop_cnt;
    logic        loop_active;
    logic        branch_taken;

    // Fractional Baud Divider State
    logic [8:0]  cur_full_period;
    logic [8:0]  div_int_cnt;
    logic [7:0]  div_frac_acc;
    logic        baud_phase;

    // Internal Pin Drive State
    logic        sclk_out;
    logic        cs_n_out;
    logic [3:0]  data_oe;
    logic [3:0]  data_out;
    logic [7:0]  aux_gpio_valid;
    logic [7:0]  aux_gpio_oe;
    logic [7:0]  aux_gpio_out;

    // Status Flags
    assign pe_busy  = (state != STATE_IDLE);
    assign pe_ready = (booted && (state != STATE_BOOT));

    // -------------------------------------------------------------------------
    // Pad Resolution & Effective Pin Sampling (Matches resolve_pads / sample_pin)
    // -------------------------------------------------------------------------
    logic [7:0] pe_pin_oe;
    logic [7:0] pe_pin_out;
    logic [7:0] sample_vec;
    int         lane_i;
    int         pad_p;

    always_comb begin
        pe_pin_oe  = 8'h00;
        pe_pin_out = 8'h00;
        gpio_oe    = 8'h00;
        gpio_out   = 8'h00;
        sample_vec = gpio_in;
        lane_i     = 0;
        pad_p      = 0;

        if (booted) begin
            // 1. Active DATA[3:0] lanes
            for (lane_i = 0; lane_i < 4; lane_i = lane_i + 1) begin
                if (data_oe[lane_i]) begin
                    pe_pin_oe[(pin_data0 + lane_i[2:0]) & 3'd7]  = 1'b1;
                    pe_pin_out[(pin_data0 + lane_i[2:0]) & 3'd7] = data_out[lane_i];
                end
            end

            // 2. Auxiliary GPIO_WR overrides
            for (pad_p = 0; pad_p < 8; pad_p = pad_p + 1) begin
                if (aux_gpio_valid[pad_p]) begin
                    pe_pin_oe[pad_p]  = aux_gpio_oe[pad_p];
                    pe_pin_out[pad_p] = aux_gpio_out[pad_p];
                end
            end

            // 3. SCLK and CS_N precedence
            pe_pin_oe[pin_sclk]  = 1'b1;
            pe_pin_out[pin_sclk] = sclk_out;

            pe_pin_oe[pin_cs_n]  = 1'b1;
            pe_pin_out[pin_cs_n] = cs_n_out;

            // 4. Apply CFG_PINS mode per pin:
            //    00 = Input (Hi-Z), 01 = Push-Pull, 10 = Open-Drain (drives 0 only)
            for (pad_p = 0; pad_p < 8; pad_p = pad_p + 1) begin
                if ((cfg_pins[pad_p*2 +: 2] == 2'b01) && pe_pin_oe[pad_p]) begin
                    gpio_oe[pad_p]    = 1'b1;
                    gpio_out[pad_p]   = pe_pin_out[pad_p];
                    sample_vec[pad_p] = pe_pin_out[pad_p];
                end else if ((cfg_pins[pad_p*2 +: 2] == 2'b10) && pe_pin_oe[pad_p] && (pe_pin_out[pad_p] == 1'b0)) begin
                    gpio_oe[pad_p]    = 1'b1;
                    gpio_out[pad_p]   = 1'b0;
                    sample_vec[pad_p] = 1'b0;
                end else begin
                    gpio_oe[pad_p]    = 1'b0;
                    gpio_out[pad_p]   = 1'b0;
                    sample_vec[pad_p] = gpio_in[pad_p];
                end
            end
        end
    end

    // -------------------------------------------------------------------------
    // Pure Helper Functions
    // -------------------------------------------------------------------------
    function automatic logic [2:0] decode_lanes(input logic [1:0] lanes_enc);
        case (lanes_enc)
            2'd0: decode_lanes = 3'd1;
            2'd1: decode_lanes = 3'd2;
            2'd2: decode_lanes = 3'd4;
            default: decode_lanes = 3'd1;
        endcase
    endfunction

    function automatic logic [3:0] calc_drive_tx_lanes(
        input logic [3:0] cur_dout,
        input logic [7:0] sr,
        input logic       msb,
        input logic [2:0] lanes,
        input logic [1:0] tx_base
    );
        logic [3:0] dout;
        dout = cur_dout;
        if (msb) begin
            if (lanes == 3'd1) begin
                dout[tx_base] = sr[7];
            end else if (lanes == 3'd2) begin
                dout[tx_base + 2'd1] = sr[7];
                dout[tx_base]        = sr[6];
            end else if (lanes == 3'd4) begin
                dout[0] = sr[4];
                dout[1] = sr[5];
                dout[2] = sr[6];
                dout[3] = sr[7];
            end
        end else begin
            if (lanes == 3'd1) begin
                dout[tx_base] = sr[0];
            end else if (lanes == 3'd2) begin
                dout[tx_base]        = sr[0];
                dout[tx_base + 2'd1] = sr[1];
            end else if (lanes == 3'd4) begin
                dout[0] = sr[0];
                dout[1] = sr[1];
                dout[2] = sr[2];
                dout[3] = sr[3];
            end
        end
        calc_drive_tx_lanes = dout;
    endfunction

    function automatic logic [7:0] calc_shift_tx_sr(
        input logic [7:0] sr,
        input logic       msb,
        input logic [2:0] lanes
    );
        if (msb) begin
            case (lanes)
                3'd1: calc_shift_tx_sr = {sr[6:0], 1'b0};
                3'd2: calc_shift_tx_sr = {sr[5:0], 2'b00};
                3'd4: calc_shift_tx_sr = {sr[3:0], 4'b0000};
                default: calc_shift_tx_sr = {sr[6:0], 1'b0};
            endcase
        end else begin
            case (lanes)
                3'd1: calc_shift_tx_sr = {1'b0, sr[7:1]};
                3'd2: calc_shift_tx_sr = {2'b00, sr[7:2]};
                3'd4: calc_shift_tx_sr = {4'b0000, sr[7:4]};
                default: calc_shift_tx_sr = {1'b0, sr[7:1]};
            endcase
        end
    endfunction

    function automatic logic [7:0] calc_sample_rx_lanes(
        input logic [7:0] sr,
        input logic       msb,
        input logic [2:0] lanes,
        input logic       rx_pin,
        input logic [2:0] p_data0,
        input logic [7:0] s_vec
    );
        logic [2:0] p0, p1, p2, p3;
        logic       b0;
        logic [1:0] pair;
        logic [3:0] nib;
        if (lanes == 3'd1) begin
            p0 = p_data0 + (rx_pin ? 3'd1 : 3'd0);
            b0 = s_vec[p0];
            calc_sample_rx_lanes = msb ? {sr[6:0], b0} : {b0, sr[7:1]};
        end else if (lanes == 3'd2) begin
            p0   = p_data0 + (rx_pin ? 3'd2 : 3'd0);
            p1   = p_data0 + (rx_pin ? 3'd3 : 3'd1);
            pair = {s_vec[p1], s_vec[p0]};
            calc_sample_rx_lanes = msb ? {sr[5:0], pair} : {pair, sr[7:2]};
        end else begin
            p0  = p_data0;
            p1  = p_data0 + 3'd1;
            p2  = p_data0 + 3'd2;
            p3  = p_data0 + 3'd3;
            nib = {s_vec[p3], s_vec[p2], s_vec[p1], s_vec[p0]};
            calc_sample_rx_lanes = msb ? {sr[3:0], nib} : {nib, sr[7:4]};
        end
    endfunction

    // -------------------------------------------------------------------------
    // Shared Memory Read Multiplexers (Eliminates duplicate mux trees)
    //   - desc_rd0: Primary descriptor / boot preamble read port
    //   - desc_rd1: Target descriptor read port for 0-cycle GOTO/LOOP/GPIO_WR(0)
    // -------------------------------------------------------------------------
    wire [4:0]  desc_addr0  = (state == STATE_BOOT) ? {3'b000, boot_idx} : seg_pc;
    wire [15:0] desc_rd0    = {desc_ram_hi[desc_addr0], desc_ram_lo[desc_addr0]};

    logic [4:0] desc_addr1;
    wire [15:0] desc_rd1    = {desc_ram_hi[desc_addr1], desc_ram_lo[desc_addr1]};

    logic [4:0] tx_rd_addr;

    // -------------------------------------------------------------------------
    // Next-State Combinational Signals
    // -------------------------------------------------------------------------
    state_t      v_state;
    logic [1:0]  v_boot_idx;
    logic        v_booted;
    logic [15:0] v_cfg_clk, v_cfg_pins, v_cfg_pinmux, v_cfg_rsvd;
    logic [2:0]  v_pin_cs_n, v_pin_sclk, v_pin_data0;
    logic        v_cpol, v_cpha, v_shift_msb;

    logic [4:0]  v_cur_pc, v_seg_pc;
    logic [15:0] v_cur_seg;
    logic [7:0]  v_tick_cnt;
    logic [3:0]  v_bit_cnt;
    logic [7:0]  v_tx_sr, v_rx_sr, v_tx_hold, v_rx_hold;
    logic        v_tx_hold_valid;
    logic        v_tx_prefetch_pend;
    logic [4:0]  v_tx_ptr, v_rx_ptr;
    logic [3:0]  v_loop_cnt;
    logic        v_loop_active;

    logic [8:0]  v_cur_full_period, v_div_int_cnt;
    logic [7:0]  v_div_frac_acc;
    logic        v_baud_phase;

    logic        v_sclk_out, v_cs_n_out;
    logic [3:0]  v_data_oe, v_data_out;
    logic [7:0]  v_aux_gpio_valid, v_aux_gpio_oe, v_aux_gpio_out;

    logic        v_tx_buf_half, v_rx_buf_half;
    logic        v_pe_done, v_branch_taken, v_tx_half_strobe, v_rx_half_strobe;

    logic        core_rx_we;
    logic [4:0]  core_rx_waddr;
    logic [7:0]  core_rx_wdata;

    // Temporary scratch variables for always_comb
    logic        do_fetch;
    logic        do_reset_baud_p0;
    logic        tx_port_used;
    logic [15:0] b_word;
    logic [8:0]  int_pre, sum_f, fh, rh;
    logic [7:0]  frac_pre;
    logic [1:0]  dir_mode, tx_base, rx_base;
    logic [2:0]  lanes;
    logic        pin_sel, rx_pin, tx_en, rx_en;
    logic [4:0]  old_rx, old_tx;
    logic [10:0] rem_bits, total_bits;
    logic [15:0] seg_w;
    int          stage_i, bit_i;

    always_comb begin
        v_state            = state;
        v_boot_idx         = boot_idx;
        v_booted           = booted;
        v_cfg_clk          = cfg_clk;
        v_cfg_pins         = cfg_pins;
        v_cfg_pinmux       = cfg_pinmux;
        v_cfg_rsvd         = cfg_rsvd;
        v_pin_cs_n         = pin_cs_n;
        v_pin_sclk         = pin_sclk;
        v_pin_data0        = pin_data0;
        v_cpol             = cpol;
        v_cpha             = cpha;
        v_shift_msb        = shift_msb;

        v_cur_pc           = cur_pc;
        v_seg_pc           = seg_pc;
        v_cur_seg          = cur_seg;
        v_tick_cnt         = tick_cnt;
        v_bit_cnt          = bit_cnt;
        v_tx_sr            = tx_sr;
        v_rx_sr            = rx_sr;
        v_tx_hold          = tx_hold;
        v_tx_hold_valid    = tx_hold_valid;
        v_tx_prefetch_pend = tx_prefetch_pend;
        v_rx_hold          = rx_hold;
        v_tx_ptr           = tx_ptr;
        v_rx_ptr           = rx_ptr;
        v_loop_cnt         = loop_cnt;
        v_loop_active      = loop_active;

        v_cur_full_period  = cur_full_period;
        v_div_int_cnt      = div_int_cnt;
        v_div_frac_acc     = div_frac_acc;
        v_baud_phase       = baud_phase;

        v_sclk_out         = sclk_out;
        v_cs_n_out         = cs_n_out;
        v_data_oe          = data_oe;
        v_data_out         = data_out;
        v_aux_gpio_valid   = aux_gpio_valid;
        v_aux_gpio_oe      = aux_gpio_oe;
        v_aux_gpio_out     = aux_gpio_out;

        v_tx_buf_half      = tx_buf_half;
        v_rx_buf_half      = rx_buf_half;

        v_pe_done          = 1'b0;
        v_branch_taken     = 1'b0;
        v_tx_half_strobe   = 1'b0;
        v_rx_half_strobe   = 1'b0;

        core_rx_we         = 1'b0;
        core_rx_waddr      = 5'd0;
        core_rx_wdata      = 8'h00;

        desc_addr1         = seg_pc;
        tx_rd_addr         = tx_ptr;
        tx_port_used       = 1'b0;

        do_fetch           = 1'b0;
        do_reset_baud_p0   = 1'b0;
        b_word             = 16'h0000;
        int_pre            = 9'd1;
        frac_pre           = 8'd0;
        sum_f              = 9'd0;
        fh                 = 9'd1;
        rh                 = 9'd1;
        dir_mode           = 2'd0;
        tx_base            = 2'd0;
        rx_base            = 2'd0;
        lanes              = 3'd1;
        pin_sel            = 1'b0;
        rx_pin             = 1'b0;
        tx_en              = 1'b0;
        rx_en              = 1'b0;
        old_rx             = 5'd0;
        old_tx             = 5'd0;
        rem_bits           = 11'd0;
        total_bits         = 11'd0;
        seg_w              = 16'h0000;
        stage_i            = 0;
        bit_i              = 0;

        if (host_we && (host_addr < 7'h40)) begin
            v_booted = 1'b0;
        end

        if (pe_abort) begin
            v_state            = STATE_IDLE;
            v_cs_n_out         = 1'b1;
            v_sclk_out         = v_cpol;
            v_data_oe          = 4'b0000;
            v_tx_hold_valid    = 1'b0;
            v_tx_prefetch_pend = 1'b0;
            v_loop_active      = 1'b0;
            v_baud_phase       = 1'b0;
        end else if (v_state == STATE_IDLE) begin
            if (pe_start) begin
                if (pe_reconfig || !v_booted) begin
                    v_state    = STATE_BOOT;
                    v_boot_idx = 2'd0;
                end else begin
                    v_seg_pc = 5'd4;
                    v_state  = STATE_FETCH;
                end
            end
        end else if (v_state == STATE_BOOT) begin
            b_word = desc_rd0;
            case (v_boot_idx)
                2'd0: begin
                    v_cfg_clk      = b_word;
                    v_div_int_cnt  = 9'd1;
                    v_div_frac_acc = 8'd0;
                    v_boot_idx     = 2'd1;
                end
                2'd1: begin
                    v_cfg_pins = b_word;
                    v_boot_idx = 2'd2;
                end
                2'd2: begin
                    v_cfg_pinmux = b_word;
                    v_pin_cs_n   = b_word[12:10];
                    v_pin_sclk   = b_word[9:7];
                    v_cpol       = b_word[5];
                    v_cpha       = b_word[4];
                    v_pin_data0  = b_word[3:1];
                    v_shift_msb  = b_word[0];
                    v_sclk_out   = b_word[5];
                    v_cs_n_out   = 1'b1;
                    v_boot_idx   = 2'd3;
                end
                2'd3: begin
                    v_cfg_rsvd         = b_word;
                    v_tx_ptr           = 5'd0;
                    v_rx_ptr           = 5'd0;
                    v_tx_buf_half      = 1'b0;
                    v_rx_buf_half      = 1'b0;
                    v_tx_hold_valid    = 1'b0;
                    v_tx_prefetch_pend = 1'b0;
                    v_seg_pc           = 5'd4;
                    v_booted           = 1'b1;
                    v_boot_idx         = 2'd0;
                    v_state            = STATE_FETCH;
                end
            endcase
        end else if (v_state == STATE_FETCH) begin
            do_reset_baud_p0 = 1'b1;
            do_fetch         = 1'b1;
        end else if (v_state == STATE_RUN) begin
            // Service pending 1-port TX_HOLD prefetch on the cycle immediately after TX_SR load
            if (v_tx_prefetch_pend) begin
                tx_rd_addr         = v_tx_ptr;
                tx_port_used       = 1'b1;
                v_tx_hold          = tx_buf[v_tx_ptr];
                v_tx_hold_valid    = 1'b1;
                v_tx_prefetch_pend = 1'b0;
                old_tx             = v_tx_ptr;
                v_tx_ptr           = v_tx_ptr + 5'd1;
                v_tx_buf_half      = v_tx_ptr[4];
                if (v_tx_ptr[4] != old_tx[4]) v_tx_half_strobe = 1'b1;
            end

            if (v_cur_seg[15:14] == 2'b10 && (sample_vec[v_cur_seg[9:7]] == v_cur_seg[10])) begin
                v_sclk_out       = v_cpol;
                do_reset_baud_p0 = 1'b1;
                do_fetch         = 1'b1;
            end else if (v_div_int_cnt <= 9'd1) begin
                int_pre  = (v_cfg_clk[15:8] == 8'd0) ? 9'd1 : {1'b0, v_cfg_clk[15:8]};
                frac_pre = v_cfg_clk[7:0];
                if (~v_baud_phase == 1'b0) begin
                    sum_f             = {1'b0, v_div_frac_acc} + {1'b0, frac_pre};
                    v_div_frac_acc    = sum_f[7:0];
                    v_cur_full_period = int_pre + {8'd0, sum_f[8]};
                    fh                = v_cur_full_period >> 1;
                    v_div_int_cnt     = (fh == 9'd0) ? 9'd1 : fh;
                end else begin
                    fh            = (v_cur_full_period >> 1) == 9'd0 ? 9'd1 : (v_cur_full_period >> 1);
                    rh            = (v_cur_full_period > fh) ? (v_cur_full_period - fh) : 9'd1;
                    v_div_int_cnt = (rh == 9'd0) ? 9'd1 : rh;
                end

                case (v_cur_seg[15:14])
                    2'b11: begin // CTRL_SEG
                        if (v_cur_seg[13:12] == 2'b00) begin
                            v_cs_n_out = 1'b1;
                            v_sclk_out = v_cpol;
                            if (v_cur_seg[11]) v_pe_done = 1'b1;
                            v_state    = STATE_IDLE;
                        end else begin
                            if (v_baud_phase == 1'b0) begin
                                v_baud_phase = 1'b1;
                            end else begin
                                v_baud_phase = 1'b0;
                                v_tick_cnt   = v_tick_cnt - 8'd1;
                                if (v_tick_cnt == 8'd0) do_fetch = 1'b1;
                            end
                        end
                    end

                    2'b10: begin // WAIT_SEG
                        if (v_baud_phase == 1'b0) begin
                            if (v_cur_seg[12]) v_sclk_out = ~v_cpol;
                            v_baud_phase = 1'b1;
                        end else begin
                            if (v_cur_seg[12]) v_sclk_out = v_cpol;
                            v_baud_phase = 1'b0;
                            if (v_tick_cnt > 8'd0) begin
                                v_tick_cnt = v_tick_cnt - 8'd1;
                                if (v_tick_cnt == 8'd0) do_fetch = 1'b1;
                            end
                        end
                    end

                    2'b00: begin // CONST_SEG
                        if (v_baud_phase == 1'b0) begin
                            if (v_cur_seg[12]) begin
                                v_sclk_out = ~v_cpol;
                                if (v_cpha == 1'b1) begin
                                    v_data_oe  = {4{v_cur_seg[11]}};
                                    v_data_out = v_cur_seg[10:7];
                                end
                            end
                            v_baud_phase = 1'b1;
                        end else begin
                            if (v_cur_seg[12]) v_sclk_out = v_cpol;
                            v_baud_phase = 1'b0;
                            v_tick_cnt   = v_tick_cnt - 8'd1;
                            if (v_tick_cnt == 8'd0) do_fetch = 1'b1;
                        end
                    end

                    2'b01: begin // DATA_SEG
                        dir_mode = v_cur_seg[11:10];
                        lanes    = decode_lanes(v_cur_seg[9:8]);
                        pin_sel  = v_cur_seg[7];
                        rx_pin   = (dir_mode == 2'b11) ? 1'b1 : pin_sel;
                        tx_en    = (dir_mode != 2'b00);
                        rx_en    = (dir_mode != 2'b01);
                        tx_base  = (dir_mode == 2'b01 && pin_sel && (lanes < 3'd4)) ? lanes[1:0] : 2'd0;

                        if (v_baud_phase == 1'b0) begin
                            if (v_cur_seg[12]) v_sclk_out = ~v_cpol;
                            if (v_cpha == 1'b0) begin
                                if (rx_en) begin
                                    v_rx_sr = calc_sample_rx_lanes(v_rx_sr, v_shift_msb, lanes, rx_pin, v_pin_data0, sample_vec);
                                end
                            end else begin
                                if (tx_en) begin
                                    v_data_out = calc_drive_tx_lanes(v_data_out, v_tx_sr, v_shift_msb, lanes, tx_base);
                                end
                                if (dir_mode == 2'b11 && pin_sel && (v_tick_cnt == 8'd1)) begin
                                    v_data_out[2] = 1'b1;
                                end
                            end
                            v_baud_phase = 1'b1;
                        end else begin
                            if (v_cur_seg[12]) v_sclk_out = v_cpol;
                            if (v_cpha == 1'b1) begin
                                if (rx_en) begin
                                    v_rx_sr = calc_sample_rx_lanes(v_rx_sr, v_shift_msb, lanes, rx_pin, v_pin_data0, sample_vec);
                                end
                            end

                            if (tx_en) begin
                                v_tx_sr = calc_shift_tx_sr(v_tx_sr, v_shift_msb, lanes);
                            end
                            v_bit_cnt  = v_bit_cnt + {1'b0, lanes};
                            v_tick_cnt = v_tick_cnt - 8'd1;

                            if (v_bit_cnt >= 4'd8) begin
                                v_bit_cnt = 4'd0;
                                if (rx_en) begin
                                    old_rx        = v_rx_ptr;
                                    v_rx_hold     = v_rx_sr;
                                    core_rx_we    = 1'b1;
                                    core_rx_waddr = v_rx_ptr;
                                    core_rx_wdata = v_rx_sr;
                                    v_rx_ptr      = v_rx_ptr + 5'd1;
                                    v_rx_buf_half = v_rx_ptr[4];
                                    if (v_rx_ptr[4] != old_rx[4]) v_rx_half_strobe = 1'b1;
                                    v_rx_sr       = 8'h00;
                                end
                                if (tx_en && (v_tick_cnt > 8'd0)) begin
                                    rem_bits = v_tick_cnt * lanes;
                                    if (!v_tx_hold_valid) begin
                                        tx_rd_addr    = v_tx_ptr;
                                        tx_port_used  = 1'b1;
                                        v_tx_sr       = tx_buf[v_tx_ptr];
                                        old_tx        = v_tx_ptr;
                                        v_tx_ptr      = v_tx_ptr + 5'd1;
                                        v_tx_buf_half = v_tx_ptr[4];
                                        if (v_tx_ptr[4] != old_tx[4]) v_tx_half_strobe = 1'b1;
                                        if (rem_bits > 11'd8) begin
                                            v_tx_prefetch_pend = 1'b1;
                                        end
                                    end else begin
                                        v_tx_sr         = v_tx_hold;
                                        v_tx_hold_valid = 1'b0;
                                        if (rem_bits > 11'd8) begin
                                            tx_rd_addr      = v_tx_ptr;
                                            tx_port_used    = 1'b1;
                                            v_tx_hold       = tx_buf[v_tx_ptr];
                                            v_tx_hold_valid = 1'b1;
                                            old_tx          = v_tx_ptr;
                                            v_tx_ptr        = v_tx_ptr + 5'd1;
                                            v_tx_buf_half   = v_tx_ptr[4];
                                            if (v_tx_ptr[4] != old_tx[4]) v_tx_half_strobe = 1'b1;
                                        end
                                    end
                                end
                            end

                            v_baud_phase = 1'b0;
                            if (v_tick_cnt == 8'd0) begin
                                if (rx_en && (v_bit_cnt > 4'd0)) begin
                                    old_rx        = v_rx_ptr;
                                    v_rx_hold     = v_rx_sr;
                                    core_rx_we    = 1'b1;
                                    core_rx_waddr = v_rx_ptr;
                                    core_rx_wdata = v_rx_sr;
                                    v_rx_ptr      = v_rx_ptr + 5'd1;
                                    v_rx_buf_half = v_rx_ptr[4];
                                    if (v_rx_ptr[4] != old_rx[4]) v_rx_half_strobe = 1'b1;
                                    v_bit_cnt     = 4'd0;
                                end
                                do_fetch = 1'b1;
                            end else begin
                                if (tx_en && (v_cpha == 1'b0 || !v_cur_seg[12])) begin
                                    v_data_out = calc_drive_tx_lanes(v_data_out, v_tx_sr, v_shift_msb, lanes, tx_base);
                                    if (dir_mode == 2'b11 && pin_sel && (v_tick_cnt == 8'd1)) begin
                                        v_data_out[2] = 1'b1;
                                    end
                                end
                            end
                        end
                    end
                endcase
            end else begin
                v_div_int_cnt = v_div_int_cnt - 9'd1;
            end
        end

        // Reset baud divider to Phase 0 if requested (STATE_FETCH or WAIT_SEG match)
        if (do_reset_baud_p0) begin
            int_pre           = (v_cfg_clk[15:8] == 8'd0) ? 9'd1 : {1'b0, v_cfg_clk[15:8]};
            frac_pre          = v_cfg_clk[7:0];
            sum_f             = {1'b0, v_div_frac_acc} + {1'b0, frac_pre};
            v_div_frac_acc    = sum_f[7:0];
            v_cur_full_period = int_pre + {8'd0, sum_f[8]};
            fh                = v_cur_full_period >> 1;
            v_div_int_cnt     = (fh == 9'd0) ? 9'd1 : fh;
        end

        // Prefetch & start next segment (2-stage unrolled using desc_rd0 and desc_rd1)
        for (stage_i = 0; stage_i < 2; stage_i = stage_i + 1) begin
            if (do_fetch) begin
                seg_w = {desc_ram_hi[v_seg_pc], desc_ram_lo[v_seg_pc]};
                do_fetch  = 1'b0;
                v_cur_pc  = v_seg_pc;
                v_seg_pc  = v_seg_pc + 5'd1;
                v_cur_seg = seg_w;

                if (seg_w[15:14] == 2'b11) begin
                    // CTRL_SEG
                    if (seg_w[13:12] != 2'b11) begin
                        if (seg_w[10]) begin
                            v_tx_ptr           = 5'd0;
                            v_tx_buf_half      = 1'b0;
                            v_tx_hold_valid    = 1'b0;
                            v_tx_prefetch_pend = 1'b0;
                        end
                        if (seg_w[9]) begin
                            v_rx_ptr      = 5'd0;
                            v_rx_buf_half = 1'b0;
                        end
                        if (seg_w[13:12] == 2'b00) begin
                            v_baud_phase = 1'b0;
                            v_state      = STATE_RUN;
                        end else if (seg_w[13:12] == 2'b01) begin
                            if (seg_w[11]) v_pe_done = 1'b1;
                            v_branch_taken = 1'b1;
                            v_seg_pc       = seg_w[4:0];
                            do_fetch       = 1'b1;
                        end else if (seg_w[13:12] == 2'b10) begin
                            if (!v_loop_active) begin
                                v_loop_cnt     = seg_w[8:5];
                                v_loop_active  = 1'b1;
                                v_branch_taken = 1'b1;
                                v_seg_pc       = seg_w[4:0];
                            end else if (v_loop_cnt > 4'd0) begin
                                v_loop_cnt     = v_loop_cnt - 4'd1;
                                v_branch_taken = 1'b1;
                                v_seg_pc       = seg_w[4:0];
                            end else begin
                                v_loop_active = 1'b0;
                                if (seg_w[11]) v_pe_done = 1'b1;
                            end
                            do_fetch = 1'b1;
                        end
                    end else begin
                        // GPIO_WR
                        v_aux_gpio_valid[seg_w[9:7]] = 1'b1;
                        v_aux_gpio_oe[seg_w[9:7]]    = seg_w[11];
                        v_aux_gpio_out[seg_w[9:7]]   = seg_w[10];
                        if (seg_w[6:0] == 7'd0) begin
                            do_fetch = 1'b1;
                        end else begin
                            v_tick_cnt   = {1'b0, seg_w[6:0]};
                            v_baud_phase = 1'b0;
                            v_state      = STATE_RUN;
                        end
                    end
                end else begin
                    v_cs_n_out   = seg_w[13];
                    v_sclk_out   = v_cpol;
                    v_baud_phase = 1'b0;

                    if (seg_w[15:14] == 2'b00) begin
                        // CONST_SEG
                        v_tick_cnt = {1'b0, seg_w[6:0]} + 8'd1;
                        if (v_cpha == 1'b0 || !seg_w[12]) begin
                            v_data_oe  = {4{seg_w[11]}};
                            v_data_out = seg_w[10:7];
                        end
                        v_state = STATE_RUN;
                    end else if (seg_w[15:14] == 2'b01) begin
                        // DATA_SEG
                        dir_mode = seg_w[11:10];
                        lanes    = decode_lanes(seg_w[9:8]);
                        pin_sel  = seg_w[7];
                        tx_base  = (dir_mode == 2'b01 && pin_sel && (lanes < 3'd4)) ? lanes[1:0] : 2'd0;
                        rx_base  = (pin_sel && (lanes < 3'd4)) ? lanes[1:0] : 2'd0;

                        v_tick_cnt         = {1'b0, seg_w[6:0]} + 8'd1;
                        v_bit_cnt          = 4'd0;
                        v_rx_sr            = 8'h00;
                        v_tx_hold_valid    = 1'b0;
                        v_tx_prefetch_pend = 1'b0;

                        if (dir_mode == 2'b00) begin
                            for (bit_i = 0; bit_i < 4; bit_i = bit_i + 1) begin
                                if (bit_i < lanes) v_data_oe[rx_base + bit_i[1:0]] = 1'b0;
                            end
                        end else if (dir_mode == 2'b01) begin
                            for (bit_i = 0; bit_i < 4; bit_i = bit_i + 1) begin
                                if (bit_i < lanes) v_data_oe[tx_base + bit_i[1:0]] = 1'b1;
                            end
                        end else if (dir_mode == 2'b10) begin
                            if (pin_sel && (lanes < 3'd4)) begin
                                for (bit_i = 0; bit_i < 4; bit_i = bit_i + 1) begin
                                    if (bit_i < lanes) v_data_oe[lanes[1:0] + bit_i[1:0]] = 1'b0;
                                end
                            end
                            for (bit_i = 0; bit_i < 4; bit_i = bit_i + 1) begin
                                if (bit_i < lanes) v_data_oe[bit_i[1:0]] = 1'b1;
                            end
                        end else begin
                            v_data_oe[0]  = 1'b1;
                            v_data_oe[1]  = 1'b0;
                            v_data_oe[2]  = 1'b1;
                            v_data_out[2] = (pin_sel && (v_tick_cnt == 8'd1) && (v_cpha == 1'b0 || !seg_w[12])) ? 1'b1 : 1'b0;
                        end

                        // Initial TX load via single shared tx_buf read port; schedule prefetch on next cycle
                        if (dir_mode != 2'b00) begin
                            old_tx        = v_tx_ptr;
                            total_bits    = v_tick_cnt * lanes;
                            tx_rd_addr    = v_tx_ptr;
                            tx_port_used  = 1'b1;
                            v_tx_sr       = tx_buf[v_tx_ptr];
                            v_tx_ptr      = v_tx_ptr + 5'd1;
                            v_tx_buf_half = v_tx_ptr[4];
                            if (v_tx_ptr[4] != old_tx[4]) v_tx_half_strobe = 1'b1;

                            if (total_bits > 11'd8) begin
                                v_tx_prefetch_pend = 1'b1;
                            end

                            if (v_cpha == 1'b0 || !seg_w[12]) begin
                                v_data_out = calc_drive_tx_lanes(v_data_out, v_tx_sr, v_shift_msb, lanes, tx_base);
                            end
                        end
                        v_state = STATE_RUN;
                    end else if (seg_w[15:14] == 2'b10) begin
                        // WAIT_SEG
                        if (!seg_w[11]) v_data_oe = 4'b0000;
                        v_tick_cnt = {1'b0, seg_w[6:0]};
                        v_state    = STATE_RUN;
                    end
                end
            end
        end
    end

    // -------------------------------------------------------------------------
    // Sequential Control & Datapath Registers (With Async Reset)
    // -------------------------------------------------------------------------
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state            <= STATE_IDLE;
            boot_idx         <= 2'd0;
            booted           <= 1'b0;
            cfg_clk          <= 16'h0100;
            cfg_pins         <= 16'h0000;
            cfg_pinmux       <= 16'h0000;
            cfg_rsvd         <= 16'h0000;
            pin_cs_n         <= 3'd1;
            pin_sclk         <= 3'd0;
            pin_data0        <= 3'd2;
            cpol             <= 1'b0;
            cpha             <= 1'b0;
            shift_msb        <= 1'b1;
            cur_pc           <= 5'd0;
            seg_pc           <= 5'd4;
            cur_seg          <= 16'h0000;
            tick_cnt         <= 8'd0;
            bit_cnt          <= 4'd0;
            tx_sr            <= 8'h00;
            rx_sr            <= 8'h00;
            tx_hold          <= 8'h00;
            tx_hold_valid    <= 1'b0;
            tx_prefetch_pend <= 1'b0;
            rx_hold          <= 8'h00;
            tx_ptr           <= 5'd0;
            rx_ptr           <= 5'd0;
            loop_cnt         <= 4'd0;
            loop_active      <= 1'b0;
            branch_taken     <= 1'b0;
            cur_full_period  <= 9'd2;
            div_int_cnt      <= 9'd1;
            div_frac_acc     <= 8'd0;
            baud_phase       <= 1'b0;
            sclk_out         <= 1'b0;
            cs_n_out         <= 1'b1;
            data_oe          <= 4'b0000;
            data_out         <= 4'b0000;
            aux_gpio_valid   <= 8'h00;
            aux_gpio_oe      <= 8'h00;
            aux_gpio_out     <= 8'h00;
            pe_done          <= 1'b0;
            tx_buf_half      <= 1'b0;
            rx_buf_half      <= 1'b0;
            tx_half_strobe   <= 1'b0;
            rx_half_strobe   <= 1'b0;
        end else begin
            state            <= v_state;
            boot_idx         <= v_boot_idx;
            booted           <= v_booted;
            cfg_clk          <= v_cfg_clk;
            cfg_pins         <= v_cfg_pins;
            cfg_pinmux       <= v_cfg_pinmux;
            cfg_rsvd         <= v_cfg_rsvd;
            pin_cs_n         <= v_pin_cs_n;
            pin_sclk         <= v_pin_sclk;
            pin_data0        <= v_pin_data0;
            cpol             <= v_cpol;
            cpha             <= v_cpha;
            shift_msb        <= v_shift_msb;
            cur_pc           <= v_cur_pc;
            seg_pc           <= v_seg_pc;
            cur_seg          <= v_cur_seg;
            tick_cnt         <= v_tick_cnt;
            bit_cnt          <= v_bit_cnt;
            tx_sr            <= v_tx_sr;
            rx_sr            <= v_rx_sr;
            tx_hold          <= v_tx_hold;
            tx_hold_valid    <= v_tx_hold_valid;
            tx_prefetch_pend <= v_tx_prefetch_pend;
            rx_hold          <= v_rx_hold;
            tx_ptr           <= v_tx_ptr;
            rx_ptr           <= v_rx_ptr;
            loop_cnt         <= v_loop_cnt;
            loop_active      <= v_loop_active;
            branch_taken     <= v_branch_taken;
            cur_full_period  <= v_cur_full_period;
            div_int_cnt      <= v_div_int_cnt;
            div_frac_acc     <= v_div_frac_acc;
            baud_phase       <= v_baud_phase;
            sclk_out         <= v_sclk_out;
            cs_n_out         <= v_cs_n_out;
            data_oe          <= v_data_oe;
            data_out         <= v_data_out;
            aux_gpio_valid   <= v_aux_gpio_valid;
            aux_gpio_oe      <= v_aux_gpio_oe;
            aux_gpio_out     <= v_aux_gpio_out;
            pe_done          <= v_pe_done;
            tx_buf_half      <= v_tx_buf_half;
            rx_buf_half      <= v_rx_buf_half;
            tx_half_strobe   <= v_tx_half_strobe;
            rx_half_strobe   <= v_rx_half_strobe;
        end
    end

    // -------------------------------------------------------------------------
    // Synchronous 1R1W Memory Arrays (No async reset -> uses compact DFFs, 0 tiehi)
    // -------------------------------------------------------------------------
    always_ff @(posedge clk) begin
        if (host_we) begin
            if (host_addr[6] == 1'b0) begin
                // 0x00..0x3F: DESC_RAM (32 x 16-bit words)
                if (host_addr[0] == 1'b0) begin
                    desc_ram_lo[host_addr[5:1]] <= host_wdata;
                end else begin
                    desc_ram_hi[host_addr[5:1]] <= host_wdata;
                end
            end else if (host_addr[5] == 1'b0) begin
                // 0x40..0x5F: TX_BUF (32 x 8-bit bytes)
                tx_buf[host_addr[4:0]] <= host_wdata;
            end
        end

        if (core_rx_we) begin
            // 0x60..0x7F: RX_BUF (32 x 8-bit bytes)
            rx_buf[core_rx_waddr] <= core_rx_wdata;
        end
    end

endmodule