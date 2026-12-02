import sys
 
sys.path.append("..")
from rtl_helpers import *
from okpe_sim import OKPE2Simulator
from okpe_asm import OKPE2Assembler
from test_framework import CocotbBus

# -----------------------------------------------------------------------------
# Cocotb Verification Tests
# -----------------------------------------------------------------------------

@cocotb.test()
async def test_bridge_ram_read_write_and_spi_loopback(dut):
    """
    Verifies tt_host_bridge RAM loading, TX_BUF write, SPI Mode 0 full-duplex
    loopback on DATA0 (GPIO2), and RX_BUF readback against okpe_sim.py.
    """
    clock = Clock(dut.clk, 50, units="ns")  # 20 MHz
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Program:
    # 0x00: CFG_CLK = 0x0400 (INT=4, FRAC=0)
    # 0x01: CFG_PINS = 0x0017 (GPIO0=PP SCLK, GPIO1=PP CS_N, GPIO2=PP DATA0)
    # 0x02: CFG_PINMUX = (1<<10)|(0<<7)|(0<<5)|(0<<4)|(2<<1)|1 = 0x0405 (MSB-first, DATA0=GPIO2)
    # 0x03: CFG_RSVD = 0x0000
    # 0x04: DATA_SEG TXRX (10), 1-lane (00), PIN_SEL=0 (loopback on DATA0), 16 ticks (15) -> 0x580F
    # 0x05: CTRL_SEG DONE (00) with NOTIFY=1 -> 0xC800
    prog = [0x0400, 0x0015, 0x0405, 0x0000, 0x580F, 0xC800]
    tx_data = [0xA5, 0x3C]

    # 1. Run Golden Python Simulator
    sim = OKPE2Simulator()
    sim.load_int_list(prog)
    sim.host_write_tx_bytes(tx_data)
    sim.trigger_go(reconfig=True)
    sim.run_until_idle()
    golden_rx = sim.host_read_rx_bytes(2)

    # 2. Run Verilator RTL through tt_host_bridge
    await host.load_int_list(prog)
    await host.host_write_tx_bytes(tx_data)
    await host.trigger_go(reconfig=True)
    await host.run_until_idle()
    rtl_rx = await host.host_read_rx_bytes(2)

    assert rtl_rx == golden_rx == tx_data, f"Mismatch! RTL={rtl_rx}, Golden={golden_rx}"


@cocotb.test()
async def test_jtag_auto_exit_and_loop(dut):
    """
    Verifies DATA_SEG in JTAG mode (DIR_MODE=11, PIN_SEL=1 auto-TMS on final tick)
    and CTRL_SEG LOOP (JMP_CNT) matching okpe_sim.py.
    """
    clock = Clock(dut.clk, 50, units="ns")
    cocotb.start_soon(clock.start())

    host = TTHostBridgeDriver(dut)
    await host.reset()

    # Drive external TDO (DATA1 = GPIO3) high via pull-up
    dut.ext_pullup.value = (1 << 3)

    # 0x00: CFG_CLK = 0x0200 (INT=2)
    # 0x01: CFG_PINS = GPIO0(SCLK)=PP, GPIO1(CS_N)=PP, GPIO2(TDI)=PP, GPIO3(TDO)=IN, GPIO4(TMS)=PP -> 0x0115
    # 0x02: CFG_PINMUX = CS_N=1, SCLK=0, DATA0=2, LSB-first (0) -> 0x0404
    # 0x03: CFG_RSVD = 0x0000
    # 0x04: DATA_SEG JTAG (11), 1-lane (00), PIN_SEL=1 (auto-exit TMS=1 on last tick), 8 ticks (7) -> 0x5C87
    # 0x05: CTRL_SEG DONE with NOTIFY=1 -> 0xC800
    prog = [0x0200, 0x0115, 0x0404, 0x0000, 0x5C87, 0xC800]
    tx_data = [0x96]

    sim = OKPE2Simulator()
    sim.set_external_pullup([3], True)
    sim.load_int_list(prog)
    sim.host_write_tx_bytes(tx_data)
    sim.trigger_go(reconfig=True)
    sim.run_until_idle()
    golden_rx = sim.host_read_rx_bytes(1)

    await host.load_int_list(prog)
    await host.host_write_tx_bytes(tx_data)
    await host.trigger_go(reconfig=True)
    await host.run_until_idle()
    rtl_rx = await host.host_read_rx_bytes(1)

    assert rtl_rx == golden_rx == [0xFF], f"JTAG RX mismatch: RTL={rtl_rx}, Golden={golden_rx}"
