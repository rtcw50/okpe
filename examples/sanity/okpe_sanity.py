# okpe_sanity.py
import os
import sys
import time
from ttboard.demoboard import DemoBoard
from ttboard.mode import RPMode
from okpe.examples.host_interface.host_interface import OKPEHost

class SanityExample:
    def __init__(self):
        self.tt = DemoBoard.get() 

    def run(self):
        """ Self-checking sanity program for OKPE
            The program is:

0400 // [0x00] CFG_CLK INT=4 FRAC=0
0015 // [0x01] CFG_PINS P0=IO P1=IO P2=IO P3=IN P4=IN P5=IN P6=IN P7=IN 
0405 // [0x02] CFG_PINMUX CS=GPIO1 SCLK=GPIO0 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
0000 // [0x03] CFG_RESERVED 0x0000
580F // [0x04] DATA_SEG CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=0 TICKS=16
C800 // [0x05] DONE NOTIFY=1 RST_TX=0 RST_RX=0

            The baud rate clock is set to the system clock divided by 4,
            GPIO pins 0,1,2 are output (IO or OUT), the rest are input (IN or HIZ)
            SCLK is Pin 0, CS_N is Pin 1, DATA0 is Pin 2
            The DATA_SEG clocks for 16 SCLK cycles, CS_N is set to 0
            DATA0 (pin 2) is the data pin. MODE is TXRX and PIN_SEL=0 which
            means the transmitted data is sampled on the same DATA0
            pin (loopback mode), thus requiring no peripheral hardware
            for this test. The DONE flag sets pe_done, and FIFO pointers
            are not reset.

            The transmit FIFO is loaded with 2 bytes, 0xA5 and 0x3C.
            On the go signal (pe_start) from the host, the data is transmitted on
            DATA0 (pin 2) while simultaneously being read from DATA0 into
            the RX FIFO. 

            The received FIFO values are compared to what was transmitted. They
            must be identical for the test to pass.
        """

        self.tt.shuttle.tt_um_rtcw50_okpe.enable()
        self.tt.mode = RPMode.ASIC_RP_CONTROL
        self.tt.uio_oe_pico.value = 0

        # Run FPGA at 1 MHz (bitstream is timed for <= 5 MHz)
        self.tt.clock_project_PWM(5_000_000)

        # Reset the project
        self.tt.reset_project(True)
        time.sleep_ms(1)
        self.tt.reset_project(False)
        time.sleep_ms(1)

        host = OKPEHost(self.tt, sys_clk_hz=5_000_000)

        prog = [0x0400, 0x0015, 0x0405, 0x0000, 0x580F, 0xC800]
        tx = [0xA5, 0x3C]

        host.load_int_list(prog)
        host.write_tx_bytes(tx)
        host.trigger_go(reconfig=True)
        status = host.wait_done()

        rx = host.read_rx_bytes(2)
        print("status:", status)
        print("rx:", [hex(b) for b in rx])
        assert rx == tx, f"loopback failed: {rx}"
        print("OKPE sanity PASS")
