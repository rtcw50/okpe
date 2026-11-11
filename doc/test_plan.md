## OKPE2 Test Plan

### Basic Segment and Timing Primitives

1. CONST_SEG and Baud Clock Divider 
   
    1. Integer Divider Accuracy

        1.   Verify that SCLK output duty cycle is 50/50

        1.   Verify pulse counts for INT = 2,4,10
    1. Fractional Divider

        1.  Verify 17361 cycles run for INT=173, FRAC=156 over 100 ticks

            115200 Baud rate test.  20Mhz is the system clock for simulation purposes.  20Mhz/115200 = 173.61.
            INT=173 + FRAC=156/256 = 173.61. So 173.61 system cycles = 1 baud. Generate 100 baud cycles. 100 * 173.61 = 17361 system cycles. Do not count preamble boot cycles.
    1. TICK Edge cases
        
        1.  TICKS=1, TICKS=128, INT=1
            
            Confirm 1 Tick for TICK=1
            Confirm 128 Ticks for TICK=2

    1. OE=0 - Clock tri-state test

            Confirm tri-state of DATA pins if OE=0
            Successively toggle OE, checking values
            of DATA0..3. Pullups enabled on DATA0..3, so
            a tri-state is seen as a 1 to the monitoring
            peripheral.

1. CTRL_SEG Sequencing
    
    1.  DONE with and without NOTIFY (verifying pe_done strobe, CS_N=1 return, SCLK=CPOL idle return).

    1. LOOP (JMP_CNT) for COUNT=1 (2 passes) and COUNT=16 (17 passes), with NOTIFY pulsing only after the final pass.

    1. GOTO (JMP_AL) with pe_abort breaking an infinite frame loop.

    1. GPIO_WR setting/clearing auxiliary pins (TICKS=0 zero-cycle vs. TICKS=N timed hold).

### Pad Controller and Pin Muxing (CFG_PINS and CFG_PINMUX)

1. Pad Drive Modes
    
    1. 00 (IN): Verify pin stays z (or follows external driver)
    1. 01 (OUT/PP): Drives hard 0 and 1
    1. 10 (OD): Actively drives 0, releases to z (pulled to 1) when
    outputing 1, and allows peripheral to pull low.

1. Pin Mux Precedence and Polarity

    1. COP=0/1 and PHA=0/1 (all 4 SPI Modes)
    1. DIR=MSB vs DIR=LSB bit ordering
    1. Non-default pin routings (eg. DATA0=GPIO4 wrapping or adjacent lanes)

### DATA_SEG SerDes and Buffer Corner Cases

1. Lane Width and Direction
    1. LANES=1 (PIN_SEL=0 half-duplex vs. PIN_SEL=1 full-duplex).
    1. LANES=2 (PIN_SEL=0 Dual SPI half-duplex vs. PIN_SEL=1 2-out/2-in full-duplex).
    1. LANES=4 (Quad SPI 4-bit nibbles per clock).
    1. MODE=JTAG (DATA0=TDI, DATA1=TDO, DATA2=TMS held 0).

1.  Sub-Byte, Multi-Byte, and Holding Register Boundaries:
    1. Partial byte flush: Shift 5 bits (TICKS=5, LANES=1) in RX mode and verify the partial byte flushes to RX_BUF.
    1. Multi-byte seamless shift: Shift 32 bits (TICKS=32, LANES=1) and verify TX_HOLD reloads TX_SR at bits 8, 16, and 24 with zero clock pause.
1. Ping-Pong Streaming (>32 Bytes) & Pointer Resets:
    1. Stream 64 bytes continuously; verify tx_half_strobe / rx_half_strobe fire at byte 16 and byte 32 (wrap-around), and that the testbench can refill the inactive 16-byte half on the fly.
    1. Verify RST_TX and RST_RX flags on LOOP, GOTO, and DONE.

### End-to-End Protocol Tests
1. 4-Wire SPI Full-Duplex BFM (Modes 0, 1, 2, 3).
1. Quad SPI (QSPI) Flash Read BFM (1-lane Command 0xEB → 4-lane Address → 8 Dummy Clocks with OE=0 → 4-lane Payload Read).
1. I2C Master + Slave BFM (Open-drain START, 7-bit Addr + R/W, WAIT_SEG for Slave ACK & Clock Stretching, Data byte, STOP).
1. UART TX + RX Loopback BFM (CLK=0 async baud timing, WAIT_SEG start-bit detection, 8N1 framing).
1. JTAG TAP Controller BFM (CONST_SEG TMS reset/navigation + DATA_SEG MODE=JTAG 32-bit IDCODE readout).