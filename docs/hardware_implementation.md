# Hardware Implementation Plan

## Introduction 

OKPE has a working demonstration on the Tiny Tapeout Demo board using the FPGA breakout board.
The following explains the host->OKPE and OKPE->host interfaces and walks through the steps to
running an example program on the FPGA.

## Tiny Tapeout Constraints

Tiny tapeout provides 8 input pins to OKPE, 8 output pins to the RP2350 host controller, 8 bi-directional pins (and IO control register). 
Additionally, a project clock pin, project reset pin is provided. All interfaces to OKPE must come through these interfaces.

This means that data and control to and from OKPE must pass through the tiny tapeout interface pins. 
A means to load segment memory, read the RX buffer, write the TX buffer, read the abort signal, send 
the ready and done signal and tx_half, rx_half signals must be provided. The tiny tapeout demo board's 
host is an RP2350 microcontroller that runs MicroPython and has the appropriate API for reading 
and writing signals.

## Bridging OKPE to the Tiny Tapeout Demo Board

### tt_host_bridge Specification (~80 Gates)

The tt_host_bridge specification defines how we get the OKPE program into the OKPE
descriptor memory, how we read and write the RX and TX FIFOs, and how OKPE communicates
its status to the host. The uio bidirectional header is OKPE's connection to real world
world peripherals -- the 8-bit communication port. ui_in[7:0] is used to send commands
to the OKPE tt_host_bridge. uo_out[7:0] is used to send signals for OKPE to the host.

   * ui_in[7:0] Pin Assignment (RP2350 → OKPE)
    
        To make the bridge completely immune to clock-domain crossing (CDC) races between the RP2350 and OKPE's clk, ui_in[5] is a Toggle Strobe (HOST_STB) synchronized through a 3-FF synchronizer + XOR edge detector (stb_edge = stb_sync[2] ^ stb_sync[1]):

    
        * Every time the RP2350 flips ui_in[5] (0 -> 1 or 1 -> 0) while holding ui_in[7:6] and ui_in[4:0] stable, tt_host_bridge executes one atomic action on a single clk cycle and echoes stb_sync[1] back on uo_out[7] (HOST_ACK).
        * If the RP2350 is running at a slower clock or manually stepping clk, it doesn't even have to wait—flipping HOST_STB once per transaction guarantees exactly one operation per toggle (no double-increments!).
        * Note how the MSB of OKPE's memories (HOST_ADDR[4]) is determined by commands 0_1000 (lower half) and 0_1001 (upper half)

| ui_in[7:6] (MODE) | Name | Strobe Action (on ui_in[5] toggle edge) | Combinational / Payload (ui_in[4:0]) |
|---|---|---|---|
| `00` | `CMD_CTRL` | Executes command encoded in `ui_in[4:0]`: <br>• `0_00xx`: Set `HOST_ADDR = {ui_in[1:0], 5'b00000}` (`0x00` DESC, `0x20` DESC2, `0x40` TX_BUF, `0x60` RX_BUF)<br> • `0_0100`: Pulse `pe_start` (1 cycle)<br>• `0_0101`: Pulse `pe_abort` (1 cycle)<br>• `0_0110`: Pulse `pe_boot` / reload preamble (`0x00..0x03`)<br>• `0_0111`: Clear sticky flags (`pe_done_sticky`, `tx_half_sticky`, `rx_half_sticky`)<br> • `0_1000`: Set `HOST_ADDR[4] = 0` (selects lower half of memory)<br>• `0_1001`: Set `HOST_ADDR[4] = 1` (selects upper half of memory)<br>• `1_aaaa`: Set `HOST_ADDR[3:0] = aaaa` (fine offset within current 16/32B block) | `ui_in[4:0]` = Command / Offset |
| `01` | `WR_HI_NIB` | `HI_NIB[3:0] <= ui_in[3:0]` (latches upper nibble `[7:4]`) | `ui_in[3:0]` = Data `[7:4]` |
| `10` | `WR_LO_COMMIT` | Writes `{HI_NIB[3:0], ui_in[3:0]}` to `RAM[HOST_ADDR]` and auto-increments `HOST_ADDR <= HOST_ADDR + 7'd1` | `ui_in[3:0]` = Data `[3:0]` |
| `11` | `RD_MUX` | When `ui_in[0] == 1`: auto-increments `HOST_ADDR <= HOST_ADDR + 7'd1` (after RP2350 samples `uo_out[7:0]`) | `ui_in[0]` = `uo_out` output mux select (`0` = Status CSR, `1` = `RAM[HOST_ADDR]`) |

   * uo_out[7:0] Output Multiplexer (OKPE → RP2350)

   Controlled combinationally by rd_ram_sel = (ui_in[7:6] == 2'b11) && (ui_in[0] == 1'b1):

   * When rd_ram_sel == 1 (RAM Readback Mode):
        * uo_out[7:0] = RAM[HOST_ADDR] (Full 8-bit byte readback in a single RP2350 GPIO read!).
   * When rd_ram_sel == 0 (Default Live Status Mode):
        * uo_out[0] = pe_ready
        * uo_out[1] = pe_busy
        * uo_out[2] = pe_done_sticky (Set by pe_done, cleared by pe_start or CMD_CTRL clear)
        * uo_out[3] = tx_buf_half (TX_PTR[4])
        * uo_out[4] = rx_buf_half (RX_PTR[4])
        * uo_out[5] = tx_half_sticky (Set by tx_half_strobe, cleared by CMD_CTRL clear or TX_BUF write)
        * uo_out[6] = rx_half_sticky (Set by rx_half_strobe, cleared by CMD_CTRL clear or RX_BUF read)
        * uo_out[7] = host_ack (Echoes synchronized HOST_STB so RP2350 can optionally verify handshake)

### Internal Bus Between tt_host_bridge and okpe_core

To keep okpe_core.sv clean and reusable, okpe_core exposes a simple synchronous byte/word memory + CSR interface:

```
// Host Memory & Control Port on okpe_core
input  logic        host_we,
input  logic [6:0]  host_addr,   // Only 5-bits [4:0], addresses RX_FIFO, TX_FIFO, or DESC memory 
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

OKPE has the ability to read or load inactive halves of the RX and TX FIFOs while
operating (transmitting or receiving) on the active halves. However, only one
simultaneous read or write can occur because we can only command OKPE through
one ui_in port. The following explains the rule.

* **Host / Engine Parallelism Rule**:

     While pe_busy == 1, okpe_core streams from the active half of TX_BUF and into the active half of RX_BUF. 
     Because tx_buf and rx_buf are separate 1R1W arrays, host writes to the inactive half of TX_BUF 
     and host reads from the inactive half of RX_BUF can overlap the engine’s accesses in the same 
     system clock cycle without stalling the protocol engine. However, the host bridge itself 
     has a single shared ui_in/uo_out command interface and one HOST_ADDR, so host-side TX refill 
     and RX flush must be time-multiplexed rather than performed in the same cycle. 
     The host must service each inactive half before the engine wraps into it.

## First Steps with the Demo Board and FPGA Breakout Board

The Tiny Tapeout FPGA development kit comes with a main demo board and an FPGA
breakout board. The essential documentation to using the boards are here:

[FPGA Breakout Board](https://tinytapeout.com/guides/fpga-breakout/)

[TT MicroPython SDK v3](https://github.com/TinyTapeout/tt-micropython-firmware)

So a couple of steps are required.

   * Getting our design on the FPGA breakout board
   * Interacting with the design via the MicroPython programming interface


First, make sure that the host computer can talk to the board:
```
sudo adduser $USER dialout
```

### First powerup

Set up a python virtual environment:
```
python -m venv .venv
pip install mpremote
```

First powerup was painless. Plug the USB cable into your Linux computer
(do the dialout group thing above first, however). 

```
mpremote connect /dev/ttyACMO fs ls
ls :
          65 VERSION
           0 bitstreams/
          85 boot.log
        2619 config.ini
           0 examples/
        4022 main.py
           0 shuttles/
```
This proves connectivity to the board and it is pre-installed with the SDK.
Get a uPython prompt with:
```
mpremote connect /dev/ttyACM0
>>>
```

Interact with the board:
```
>>> from ttboard.boot.demoboard_detect import DemoboardDetect
>>> from ttboard.demoboard import DemoBoard
>>> DemoboardDetect.probe()
True
>>> tt = DemoBoard.get()
BOOT: Demoboard hosting an FPGA, setting mode to manual inputs
BOOT: Demoboard starting up in mode ASIC_MANUAL_INPUTS
BOOT: Setting mode to ASIC_MANUAL_INPUTS
BOOT: Setting mode to ASIC_MANUAL_INPUTS
BOOT: Setting mode to ASIC_MANUAL_INPUTS
BOOT: Enable design tt_um_factory_test
Configuring PIO with frequency: 16000000 Hz
State machine activated
SS low, starting transmission
Transmission complete, total bytes: 104090
State machine deactivated, SS high
BOOT: Resetting system clock to default 125000000.0Hz
BOOT: In "manual inputs" mode but clock freq set--setting up for CLK/RST RP ctrl
BOOT: Setting RP2040 system clock to 133000000Hz
BOOT: Clocking at 10Hz
BOOT: First time loading: Toggling project reset
BOOT: Changing reset to output mode
>>> tt.shuttle
<ProjectMux for FPGA with 2 projects>
>>> tt.shuttle.enabled
<BitStream tt_um_factory_test>

>>> import os
>>> print (tt.shuttle)
Shuttle FPGA
>>> print (tt.shuttle.enabled)
<BitStream tt_um_factory_test>
>>> print (tt.uo_out[2])
0
>>> os.uname().machine
'TinyTapeout RP2350B Core with RP2350'
>>> machine.freq()
133000000
>>> tt.is_auto_clocking
True
>>> tt.auto_clocking_freq
10
>>> tt.clock_project_PWM(5000)
ttboard.demoboard: Clocking at 5000Hz
<PWM slice=0 channel=0 invert=0>
>>> tt.auto_clocking_freq
5000
```
Ctrl-x exits mpremote. There's no indication of a 
safe USB removal procedure, just unplug the USB.

OK, we've now established that the factory_test bitfile is present
in the uPython filesystem. Let's flash the FPGA with this bitfile
and explore the interfaces in more detail.

We'll need to write an OKPE controller using the tt API. We'll
have to load the segments, load the TX_BUF, read the RX_BUF.
We'll observe the OKPE port with a logic analyzer. 

From the tt-micropython-firmware page:
```
Note that these are all named from the ASICs point of view, i.e. you--from the RP2 user side--will be writing to the inputs (ui_in) and reading from the outputs (uo_out).
```

### Copy the tt_um_rtcw50_okpe.bin bitfile to the demo board

```
mpremote fs cp <linux_host_path>/okpe/build/tt_um_rtcw50_okpe.bin :/bitstreams
mpremote connect /dev/ttyACM0
```

It may be necessary to reset the board in order to see the tt_um_rtcw50_okpe
design with the tt.shuttle interfaces.

```
mpremote reset
```
or
```
>>>import machine
>>>machine.reset()
```
Get back to the uPython prompt with
```
mpremote connect /dev/ttyACM0
```

If the tt_um_rtcw50_okpe.bin file is in the /bitstreams directory,
you can query the machine:

```
>>>tt
<DemoBoard in ASIC_MANUAL_INPUTS, auto-clocking @ 100 FPGA project '<BitStream tt_um_rtcw50_okpe>'>
```

### Running the Sanity Example

The OKPE distribution contains several examples. The SanityExample is an
SPI-like loopback example that requires no hardware connected the uio PMOD
header. It demonstrates some key features of OKPE.

To run the example, copy the example from the okpe/example distribution
directory to the board:

mpremote fs cp -r <path-to-dir>/okpe/examples/ :/okpe

```
>>> from okpe.examples.sanity.okpe_sanity import SanityExample
>>> se = SanityExample()
>>> se.run()
tboard.fpga.fpga_mux: Enable design tt_um_rtcw50_okpe
Configuring PIO with frequency: 16000000 Hz
State machine activated
SS low, starting transmission
Transmission complete, total bytes: 104090
State machine deactivated, SS high
ttboard.demoboard: Resetting system clock to default 125000000.0Hz
ttboard.demoboard: Setting RP2040 system clock to 133000000Hz
ttboard.demoboard: Clocking at 100Hz
ttboard.demoboard: Was auto-clocking @ 100 but stopping for mode change
ttboard.pins.pins: Setting mode to ASIC_RP_CONTROL
ttboard.demoboard: Setting RP2040 system clock to 130000000Hz
ttboard.demoboard: Clocking at 5000000Hz
ttboard.demoboard: Changing reset to output mode
status: {'rx_half_sticky': 0, 'host_ack': 1, 'pe_busy': 0, 'tx_buf_half': 0, 'pe_ready': 1, 'rx_buf_half': 0, 'tx_half_sticky': 0, 'pe_done': 1}
rx: ['0xa5', '0x3c']
OKPE sanity PASS
>>> 
```

#### Explaining the Sanity Example

The SanityExample demonstrates the host_interface API, which implements
the OKPE host command set (loading memory, reading memory, OKPE control and status)
and runs a self-contained program (no external hardware required). The program
is simple, but not the simplest OKPE program but serves well to demonstrate
the basic capabilities of OKPE.

In the distribution, you will find the following:
```
examples/
├── host_interface
│   └── host_interface.py
└── sanity
    ├── okpe_sanity.py
```
The host_interface directory contains host_interface.py, which the Host->OKPE->Host API implementation
The APIs are used by the host to communicate with OKPE. 
the sanity/okpe_sanity.py is the example program.

The OKPE kernel is as follows:

```
400 // [0x00] CFG_CLK INT=4 FRAC=0
0015 // [0x01] CFG_PINS P0=IO P1=IO P2=IO P3=IN P4=IN P5=IN P6=IN P7=IN 
0405 // [0x02] CFG_PINMUX CS=GPIO1 SCLK=GPIO0 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
0000 // [0x03] CFG_RESERVED 0x0000
580F // [0x04] DATA_SEG CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=0 TICKS=16
C800 // [0x05] DONE NOTIFY=1 RST_TX=0 RST_RX=0

```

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

Here's a description of the essential part of the example:

```
        host = OKPEHost(self.tt, sys_clk_hz=5_000_000)            # Get the host interface

        prog = [0x0400, 0x0015, 0x0405, 0x0000, 0x580F, 0xC800]   # OKPE kernel to load into DESC memory

        tx = [0xA5, 0x3C]                                         # Data to transmit (and receive via loopback)

        host.load_int_list(prog)                                  # Load DESC memory
        host.write_tx_bytes(tx)                                   # Write TX FIFO
        host.trigger_go(reconfig=True)                            # Start the kernel
        status = host.wait_done()                                 # Wait for done signal

        rx = host.read_rx_bytes(2)                                # Read the RX FIFO
        print("status:", status)                                  # Print the status signals
        print("rx:", [hex(b) for b in rx])                        # Print the RX FIFO contents
        assert rx == tx, f"loopback failed: {rx}"                 # Check for equivalence to what was transmitted
        print("OKPE sanity PASS")                                 
```

Here's a logic analyzer capture of SanityExample in action:

![SanityExample](../examples/sanity/SanityExample.png)