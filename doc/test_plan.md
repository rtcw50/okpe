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