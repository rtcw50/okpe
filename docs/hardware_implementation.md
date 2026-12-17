# Hardware Implementation Plan

## Introduction 

OKPE now has a working (frozen if no bugs are found) software simulator call okpe_sim.py. Testing has been completed by using a "PinBus" interface to connect various serial protocol models (spi, jtag, etc.) to the PinBus and communicated between the two python-based models.

Ultimately, we are targeting to be accepted for inclusion in a Tiny Tapeout tile and getting a real chip back with our design instantiated. This requires a SystemVerilog implementation and the entire backend chip flow (netlist generation, timing closure, physical layout). Before then we will be implementing the design on Tiny Tapeout's demo board with the Tiny Tapeout FPGA daughter board. Here we'll verify out hardware design.

## Tiny Tapeout Constraints

Tiny tapeout provides 8 input pins to OKPE, 8 output pins to the RP2040 host controller, 8 bi-directional pins (and IO control register). Additionally, a clock, enable, and reset pin is provided. All interfaces to OKPE must come through these interfaces.

This means that data and control to and from OKPE must pass through the tiny tapeout interface pins. A means to load segment memory, read the RX buffer, write the TX buffer, read the abort signal, send the ready and done signal and tx_half, rx_half signals must be provided. The tiny tapeout demo board's host is an RP2040 microcontroller that runs MicroPython and has the appropriate API for reading and writing signals.

## Bridging OKPE to the Tiny Tapeout Demo Board

### tt_host_bridge Specification (~80 Gates)

   * ui_in[7:0] Pin Assignment (RP2040 → OKPE2)
    
        To make the bridge completely immune to clock-domain crossing (CDC) races between the RP2040 and OKPE2's clk, ui_in[5] is a Toggle Strobe (HOST_STB) synchronized through a 3-FF synchronizer + XOR edge detector (stb_edge = stb_sync[2] ^ stb_sync[1]):

    
        * Every time the RP2040 flips ui_in[5] (0 -> 1 or 1 -> 0) while holding ui_in[7:6] and ui_in[4:0] stable, tt_host_bridge executes one atomic action on a single clk cycle and echoes stb_sync[1] back on uo_out[7] (HOST_ACK).
        * If the RP2040 is running at a slower clock or manually stepping clk, it doesn't even have to wait—flipping HOST_STB once per transaction guarantees exactly one operation per toggle (no double-increments!).
        * Note how the MSB of OKPE's memories (HOST_ADDR[4]) is determined by commands 0_1000 (lower half) and 0_1001 (upper half)

| ui_in[7:6] (MODE) | Name | Strobe Action (on ui_in[5] toggle edge) | Combinational / Payload (ui_in[4:0]) |
|---|---|---|---|
| `00` | `CMD_CTRL` | Executes command encoded in `ui_in[4:0]`: <br>• `0_00xx`: Set `HOST_ADDR = {ui_in[1:0], 5'b00000}` (`0x00` DESC, `0x20` DESC2, `0x40` TX_BUF, `0x60` RX_BUF)<br> • `0_0100`: Pulse `pe_start` (1 cycle)<br>• `0_0101`: Pulse `pe_abort` (1 cycle)<br>• `0_0110`: Pulse `pe_boot` / reload preamble (`0x00..0x03`)<br>• `0_0111`: Clear sticky flags (`pe_done_sticky`, `tx_half_sticky`, `rx_half_sticky`)<br> • `0_1000`: Set `HOST_ADDR[4] = 0` (selects lower half of memory)<br>• `0_1001`: Set `HOST_ADDR[4] = 1` (selects upper half of memory)<br>• `1_aaaa`: Set `HOST_ADDR[3:0] = aaaa` (fine offset within current 16/32B block) | `ui_in[4:0]` = Command / Offset |
| `01` | `WR_HI_NIB` | `HI_NIB[3:0] <= ui_in[3:0]` (latches upper nibble `[7:4]`) | `ui_in[3:0]` = Data `[7:4]` |
| `10` | `WR_LO_COMMIT` | Writes `{HI_NIB[3:0], ui_in[3:0]}` to `RAM[HOST_ADDR]` and auto-increments `HOST_ADDR <= HOST_ADDR + 7'd1` | `ui_in[3:0]` = Data `[3:0]` |
| `11` | `RD_MUX` | When `ui_in[0] == 1`: auto-increments `HOST_ADDR <= HOST_ADDR + 7'd1` (after RP2040 samples `uo_out[7:0]`) | `ui_in[0]` = `uo_out` output mux select (`0` = Status CSR, `1` = `RAM[HOST_ADDR]`) |

   * uo_out[7:0] Output Multiplexer (OKPE2 → RP2040)

   Controlled combinationally by rd_ram_sel = (ui_in[7:6] == 2'b11) && (ui_in[0] == 1'b1):

   * When rd_ram_sel == 1 (RAM Readback Mode):
        * uo_out[7:0] = RAM[HOST_ADDR] (Full 8-bit byte readback in a single RP2040 GPIO read!).
   * When rd_ram_sel == 0 (Default Live Status Mode):
        * uo_out[0] = pe_ready
        * uo_out[1] = pe_busy
        * uo_out[2] = pe_done_sticky (Set by pe_done, cleared by pe_start or CMD_CTRL clear)
        * uo_out[3] = tx_buf_half (TX_PTR[4])
        * uo_out[4] = rx_buf_half (RX_PTR[4])
        * uo_out[5] = tx_half_sticky (Set by tx_half_strobe, cleared by CMD_CTRL clear or TX_BUF write)
        * uo_out[6] = rx_half_sticky (Set by rx_half_strobe, cleared by CMD_CTRL clear or RX_BUF read)
        * uo_out[7] = host_ack (Echoes synchronized HOST_STB so RP2040 can optionally verify handshake)

### Internal Bus Between tt_host_bridge and okpe2_core

To keep okpe2_core.sv clean and reusable, okpe2_core exposes a simple synchronous byte/word memory + CSR interface:

```
// Host Memory & Control Port on okpe2_core
input  logic        host_we,
input  logic [6:0]  host_addr,   // 0x00..0x7F (128-byte unified address)
input  logic [7:0]  host_wdata,
output logic [7:0]  host_rdata,
input  logic        pe_start,
input  logic        pe_abort,
input  logic        pe_boot,     // Optional explicit re-boot trigger
output logic        pe_ready,
output logic        pe_busy,
output logic        pe_done,
output logic        tx_buf_half,
output logic        rx_buf_half,
output logic        tx_half_strobe,
output logic        rx_half_strobe
```

* Dual-Port / Arbitration Rule: 

    While pe_busy == 1, okpe2_core reads DESC_RAM/TX_BUF and writes RX_BUF, while tt_host_bridge can simultaneously refill the inactive half of TX_BUF (host_we) and read the inactive half of RX_BUF (host_rdata) without stalling the protocol engine.