# OKPE Architecture
### Designed with input from Gemini 3.8 Flash and Gemini 4 Argon

# Introduction

okpe2 is an experimental hardware design of a generic serial protocol engine (PE). That is, we're designing an ASIC or a module that can be 
an SPI, I2C, CAN, or other serial peripheral by means of a programmable engine. Initially, we're targeting a device with 8 GPIO pins. The engine
will consist of one independent generator, but is architected such that
additional GPIO pins and protocol engines could be added in the future. 


A goal is to be small: 1K to 2K gates, excluding memory.

# Architecture Overview

My very first prompt to the Gemini 3.8 Flash LLM was this:

```
"The 'program' is a description of signals in 'print on change' format. That is, the 'program' would describe the change in the signal over time... For example, if I invent a protocol where the preamble is 20 'ones' followed by 2 'zeros' followed by 10 'ones' and then a payload packet of 10 bytes..."
```

The LLM came up with 3 possible architectures which would not 
violate the Raspberry Pi's PIO design patents. The first, architecture
A, is a packet/frame descriptor sequence/state engine. The second, architecture B, is a tiny deterministic RISC CPU. Thirdly, architecture C, is along the lines of timer/shifter engine to generate pulses.

We've chosen Architecture A (okpe2) since its long-lived provenance make it
resistant to patent challenges. It can be implemented in 800-1200 gates,
and is perfect for state driven protocols such as JTAG and I2C.

The architecture consists of 16-bit configuration words and 16-bit segment descriptors. Configuration and segment descriptors live in 
byte addressable memory and live in the host's address space, making
TX/RX FIFO transfers transparent to and from the host and engine.

We retain the first 3 preamble configuration settings from the original
okpe design.

Below we describe the operation of the protocol engine.

## Execution State Machine
A host controller determines when the protocol engine begins. Prior
to starting the PE, the PE's memory mapped configuration and 
segment descriptors are loaded into memory. The PE consists of a 4-state FSM. A control signal write
initiates the PE's operation into IDLE state. 

### IDLE State 

```
                  Host writes GO=1
                         │
                         ▼
                    ┌─────────┐
                    │  IDLE   │◀───────────────────┐
                    └────┬────┘                    │
                         │ (First run / Reset)     │
                         ▼                         │
                    ┌─────────┐                    │
                    │  BOOT   │ (Loads 4 Preamble  │
                    └────┬────┘  Words 0x00..0x03) │
                         │                         │ CTRL_SEG (HALT)
                         ▼                         │
              ┌────▶┌───────────┐                  │
              │     │ FETCH_SEG │──────────────────┘
              │     └─────┬─────┘
              │           │ (1 Clock Cycle: Latches RAM[SEG_PC] into CUR_SEG)
              │           ▼
              │     ┌───────────┐
              └─────│  RUN_SEG  │ (Runs for TICKS baud cycles;
   Next Segment     └───────────┘  streams TX_BUF/RX_BUF every 8 bits)
  (TICKS == 0)
```
### BOOT State (On reset/reconfiguration - 4 system clocks) 

The PE reads the first four 16-bit words. This is the configuration
preamble.

1. Cycle 0 (Word 0x0 -> CFG_CLK): Latches the integer and fractional
clock divider registers and starts the baud-tick generator.

2. Cycle 1 (Word 0x1 -> CFG_PINS): Configures the 8 GPIO pads (input, push-pull/tri-state, or open-drain)

3. Cycle 2 (Word 0x2 -> CFG_PINMUX): Latches the pin routing (CS_N, 
SCLK, DATA0 base) and configures DIR bit (MSB or LSB), and CPOL CPHA clock modes 

4. Cycle 3 (Word 0x0 -> 0000): Reserved for future use, NOP.

Note: On subsequent packets using the same protocol, the host just 
signals GO without the Boot Phase and execution begins at the first
segment descriptor in the FETCH_SEG state.

### FETCH_SEG State (Loading a Segment Descriptor)

Now the sequencer fetches the 16-bit Segment Descriptor at RAM[SEG_PC] into the CUR_SEG[15:0] instruction register and increments SEG_PC = SEG_PC + 1.

The hardware looks at the top 2 bits CUR_SEG[15:14] (SEG_TYPE) and sets up the segment hardware:

* If SEG_TYPE == 00 (CONST_SEG):

   * Loads the 7-bit TICK_CNT counter with CUR_SEG[6:0].
   * Sets the CS_N pin to CUR_SEG[13].
   * Sets the hardware clock generator enable to CUR_SEG[12] (CLK_EN).
   * Sets the 4 DATA[3:0] output enables to CUR_SEG[11] (OE) and drives CUR_SEG[10:7] (PIN_VAL[3:0]) onto the DATA pins.
   * Transitions to RUN_SEG.

* If SEG_TYPE == 01 (DATA_SEG):

   * Loads TICK_CNT with CUR_SEG[6:0].
   * Sets CS_N ([13]) and CLK_EN ([12]).
   * Resets the 3-bit sub-byte bit counter BIT_CNT = 0.
   * If TX is enabled (DIR_MODE is TX or TXRX): Immediately reads 1 byte from the Unified RAM TX buffer (TX_SR <= RAM_BYTE[0x40 + TX_PTR]) and increments TX_PTR <= TX_PTR + 1.
   * Transitions to RUN_SEG.

* If SEG_TYPE == 10 (WAIT_SEG):

   * Loads TICK_CNT with CUR_SEG[6:0] (as the optional timeout counter).
   * Transitions to RUN_SEG, where it monitors the selected physical pin (GPIO[PIN_IDX] == POL).

* If SEG_TYPE == 11 (CTRL_SEG):

   * Executes immediately (no RUN_SEG ticks needed!):
   * If NOTIFY == 1, pulses the pe_done output strobe for 1 system cycle to tell the host the frame is finished.
   * If RST_PTR == 1, resets TX_PTR = 0 and RX_PTR = 0.
   * Either Halts (returns FSM to IDLE, waiting for the next GO from the host) or Branches (SEG_PC <= TARGET_ADDR and fetches the next descriptor).

### RUN_SEG State (Execute the waveform on Every Baud Tick)
While in RUN_SEG, the engine steps on every baud tick from the fractional clock divider:

* Clock Generation (if CLK_EN == 1):
   * Each baud tick consists of two half-cycles (Phase 0 and Phase 1).
   * The hardware clock flip-flop automatically toggles SCLK (!CPOL on the leading edge, back to CPOL on the trailing edge).
* If Running CONST_SEG:
   * Simply holds the constant PIN_VAL[3:0] on the pins, decrements TICK_CNT, and when TICK_CNT == 0, moves back to FETCH_SEG for the next descriptor!
* If Running DATA_SEG:
   * On the shift edge (determined by CPHA), shifts 1, 2, or 4 bits (LANES) out of TX_SR[7:0] onto DATA pins.
   * On the sample edge, samples 1, 2, or 4 bits from the DATA pins into RX_SR[7:0].
   * Adds LANES (1, 2, or 4) to BIT_CNT.
   * Whenever BIT_CNT wraps past 7 (8 bits transferred):
      * If RX is active: writes RX_SR[7:0] into Unified RAM at RAM_BYTE[0x60 + RX_PTR] and increments RX_PTR.
      * If TX is active (and TICK_CNT > 0): reads the next byte RAM_BYTE[0x40 + TX_PTR] into TX_SR[7:0] and increments TX_PTR!
   * Decrements TICK_CNT. When TICK_CNT == 0:
      * If RX was active and BIT_CNT != 0 (a partial byte like 5 bits was received), flushes RX_SR[7:0] to RAM_BYTE[0x60 + RX_PTR++].
      * Moves back to FETCH_SEG!

## System Block Diagram
```

                           HOST CPU / SYSTEM BUS
              (Byte / Half-Word / Word Read & Write Interface)
                                     │
         ┌───────────────────────────┼───────────────────────────┐
         │                           │                           │
         ▼                           ▼                           ▼
┌─────────────────┐         ┌─────────────────┐         ┌─────────────────┐
│    DESC_RAM     │         │     TX_BUF      │         │     RX_BUF      │
│  0x00 .. 0x3F   │         │  0x40 .. 0x5F   │         │  0x60 .. 0x7F   │
│ (32x16b Words)  │         │   (32 Bytes)    │         │   (32 Bytes)    │
└────────┬────────┘         └────────┬────────┘         └────────▲────────┘
         │                           │◄── TX_PTR[4:0]            │◄── RX_PTR[4:0]
         │ 16-bit Bus                ▼                           │
         │                  ┌─────────────────┐         ┌────────┴────────┐
         ├─────────────────►│  TX_HOLD (8b)   │         │  RX_HOLD (8b)   │
         │ (Preamble Load)  └────────┬────────┘         └────────▲────────┘
         ▼                           │ Parallel                  │ Parallel
┌─────────────────┐                  ▼ Load                      │ Dump
│ Static Config   │         ┌─────────────────┐         ┌────────┴────────┐
│ memory          │         │   TX_SR (8b)    │         │   RX_SR (8b)    │
│ • CFG_CLK       │         │ (1/2/4b Shift)  │         │ (1/2/4b Sample) │
│ • CFG_PINS      │         └────────┬────────┘         └────────▲────────┘
│ • CFG_PINMUX    │                  │                           │
└────────┬────────┘                  │     ┌─────────────────────┘
         │                           ▼     │
         │        ┌────────────────────────┴─────────────────────┐
         │        │        Prefetch Sequencer & Control FSM      │
         │        │  • PC (5b), CUR_SEG (16b), NEXT_SEG Prefetch │
         │        │  • TICK_CNT (7b), BIT_CNT (3b), LOOP_CNT (4b)│
         │        └──────┬───────────────────────────────┬───────┘
         │               │                               │
         ▼               ▼                               ▼
┌─────────────────────────────┐                 ┌─────────────────────────┐
│  Fractional Baud Generator  │                 │   Host Control/Status   │
│  • 8b Int + 8b Frac Divider │                 │  • pe_start / pe_abort  │
│  • Phase 0 / Phase 1 Gen    │                 │  • pe_busy  / pe_done   │
└────────────────┬────────────┘                 │  • tx/rx_half_strobe    │
                 │                              │  • tx/rx_buf_half       │
                 ▼                              └─────────────────────────┘
┌─────────────────────────────────────────────────────────────────────────┐
│                    8-Pin Crossbar & Pad Controller                      │
│  • SCLK Gen (CPOL/CPHA), CS_N Gen, DATA[3:0] Lane Steering, GPIO_WR     │
│  • Per-Pin Mode Control: Input (Hi-Z), Push-Pull, Open-Drain            │
└────┬─────────┬─────────┬─────────┬─────────┬─────────┬─────────┬────────┘
     │         │         │         │         │         │         │
     ▼         ▼         ▼         ▼         ▼         ▼         ▼
   GPIO0     GPIO1     GPIO2     GPIO3     GPIO4     GPIO5   GPIO6..7
```
The protocol engine (PE) sequencer is designed to interact with a host
controller. The host controller's main task is to handle the PE's signals
(start execution, end of execution, data fill requests, etc.). The host
writes and reads to the PE's memory mapped transmit and receive buffers
(TX_BUF, RX_BUF). The kernel contains descriptors that reside in memory mapped descriptor ram (DESC_RAM). Configuration information is stored in static
configuration memory (also memory mapped). A fraction baud generator 
is responsible for typical protocol clocking and is derived from an
integer/fractional prescalar of the main system clock. Transmit
and receive shift register (TX_SR, RX_SR) are responsible for shifting
the respective data in/out to the 8 pins of the PE. The prefetch
sequencer controller the advance of a program counter through the segments
to effect the desired waveform shape on the configured pins.

## Configuration Words
|RAM Word          |Name            |Content                                              |
|------------------|----------------|-----------------------------------------------------|
|0x00                |CFG_CLK         |[15:8] Integer prescaler, [7:0] Fractional prescaler |
|0x01              |CFG_PINS        |Configure GPIO as input, output/tri-state or open drain        |
|0x02              |CFG_PINMUX      |Pin routing word (as defined above)                  |
|0x03              |RESERVED      |Reserved for future use |
|0x04              |First Segment Descriptor|Execution starts here at PC=4                       |
|…                   |Segment Descriptor       |              |

## Memory Map

The configuration words (preamble), segment descriptors, and 
TX,RX FIFOs share a single memory-mapped byte-addressable block. 

The unified address space is a host-visible mapping and does not
constrain the PE's internal data paths. 

Descriptor fetch and TX_SR/RX_SR transfers use independent memory ports driven by independent pointers; neither access can be delayed by the other, and both may proceed in the same system clock cycle. Each path may independently stall the engine: an empty TX_FIFO at DATA_SEG entry, or a descriptor unavailable at a segment boundary, each hold the pins and advance no protocol time. The descriptor path never stalls on FIFO state, and the FIFO path never stalls on fetch latency.



| Byte Address | 16-bit Word Addr | Region Name | Description |
| :--- | :--- | :--- | :--- |
| 0x00 .. 0x07 | Word 0x00 .. 0x03 | Config Preamble | 4-word hardware configuration (CFG_CLK, CFG_PINS, CFG_PINMUX, RESERVED) |
| 0x08 .. 0x3F | Word 0x04 .. 0x1F | Segment Descriptors | Up to 28 executable 16-bit Segment Descriptors (SEG_PC = 4..31) |
| 0x40 .. 0x5F | (Byte/Word R/W) | TX_BUF (32 Bytes) | Transmit byte buffer indexed by TX_PTR[4:0] (0..31) |
| 0x60 .. 0x7F | (Byte/Word R/W) | RX_BUF (32 Bytes) | Receive byte buffer indexed by RX_PTR[4:0] (0..31) |


## Host Interface & Memory Architecture

### Unified Memory Map (128 Bytes)

OKPE presents a simple 128-byte byte-addressable memory map to the Host CPU, divided into three regions:

| Byte Address | Size | Name | Description |
| :--- | :--- | :--- | :--- |
| `0x00 .. 0x3F` | 64 Bytes | `DESC_RAM` | 32 x 16-bit words: 4 Config Preamble words (`0x00..0x03`) + 28 Segment Descriptors (`0x04..0x1F`). |
| `0x40 .. 0x5F` | 32 Bytes | `TX_BUF` | Transmit data buffer, indexed by the 5-bit `TX_PTR` (`0..31`). |
| `0x60 .. 0x7F` | 32 Bytes | `RX_BUF` | Receive data buffer, indexed by the 5-bit `RX_PTR` (`0..31`). |

Because `TX_BUF` and `RX_BUF` are memory-mapped, the Host CPU can write or read payload data using single-byte, 16-bit half-word, or 32-bit word accesses.

### Hardware Data Path & Holding Registers

To guarantee continuous, gapless bit streaming across segment and byte boundaries without stalling the serial clock (`SCLK`), OKPE uses a two-stage pipeline:

1. **Descriptor Prefetch Pipeline:**
   * While the current segment executes in the `RUN` state, the sequencer prefetches the next 16-bit descriptor into a shadow buffer on the final cycle of the final tick.
   * Back-to-back waveform segments (`CONST_SEG`, `DATA_SEG`, `WAIT_SEG`, `GPIO_WR`) transition with zero dead cycles between segments.

2. **Byte Holding Registers (`TX_HOLD` / `RX_HOLD`):**
   * An 8-bit `TX_HOLD` register sits between `TX_BUF` and the 8-bit shift register (`TX_SR`).
   * While `TX_SR` actively shifts out the current byte (`BIT_CNT = 0..7`), the hardware pre-reads `TX_BUF[TX_PTR]` into `TX_HOLD` and increments `TX_PTR`.
   * On the clock edge where the 8th bit finishes shifting, `TX_SR` parallel-loads the next byte directly from `TX_HOLD` in a single cycle, ensuring zero delay between the 8th and 9th bits.
   * Similarly, when `RX_SR` completes a byte, it transfers the completed byte into `RX_HOLD` to be written to `RX_BUF[RX_PTR]` while `RX_SR` immediately begins sampling the next incoming bit.

### Continuous Streaming (Ping-Pong Buffer Mode)

`TX_PTR` and `RX_PTR` are 5-bit binary counters (`0..31`) that automatically wrap around from `31` (`0x1F`) to `0` (`0x00`) when incremented, unless explicitly reset by a `CTRL_SEG` (`RST_TX` / `RST_RX`).

To support gapless transfers larger than 32 bytes (e.g., 64-byte QSPI flash bursts or long display frames), OKPE exposes **Half-Buffer Watermark** signals derived directly from the MSB (Bit 4) of `TX_PTR` and `RX_PTR`:

* **Lower Half (`PTR[4] == 0`):** Engine is accessing bytes `0..15`. The Upper Half (`16..31`) is free for the Host to refill or read.
* **Upper Half (`PTR[4] == 1`):** Engine is accessing bytes `16..31`. The Lower Half (`0..15`) is free for the Host to refill or read.

Whenever `TX_PTR[4]` or `RX_PTR[4]` toggles (crossing the 16-byte boundary at index 16 or wrapping at index 0), OKPE pulses a status strobe (`tx_half_strobe` / `rx_half_strobe`), giving the Host 16 full bytes of serial transmission time to service the inactive half of the buffer before the pointer wraps around.

### Host Control & Status Signals

At the hardware module boundary, the Host interacts with OKPE via the following control and status signals:

| Signal | Direction | Description |
| :--- | :--- | :--- |
| `pe_start` | Host $\rightarrow$ PE | Pulse high for 1 system clock to load the 4-word preamble and begin execution at `PC = 4`. |
| `pe_abort` | Host $\rightarrow$ PE | Forces the engine back to `IDLE`, deasserts `CS_N`, and parks `SCLK`. |
| `pe_busy` | PE $\rightarrow$ Host | High whenever the engine is actively executing (`BOOT`, `FETCH`, or `RUN` states). |
| `pe_ready` | PE $\rightarrow$ Host | Signal asserted when boot is complete and state != `BOOT`. This indicates pins are configured and set to their post-boot state |
| `pe_done` | PE $\rightarrow$ Host | Strobe asserted for 1 system cycle when a `CTRL_SEG` with `NOTIFY=1` completes. |
| `tx_half_strobe` | PE $\rightarrow$ Host | Strobe asserted when `TX_PTR[4]` toggles (16-byte half-buffer boundary crossed). |
| `rx_half_strobe` | PE $\rightarrow$ Host | Strobe asserted when `RX_PTR[4]` toggles (16-byte half-buffer boundary crossed). |
| `tx_buf_half` | PE $\rightarrow$ Host | Current value of `TX_PTR[4]` (`0` = PE in lower 16B, `1` = PE in upper 16B). |
| `rx_buf_half` | PE $\rightarrow$ Host | Current value of `RX_PTR[4]` (`0` = PE in lower 16B, `1` = PE in upper 16B). |
## Segment Descriptors

1. CONST_SEG (Constant / Preamble Segment): Drive VAL (0, 1, or Hi-Z) onto selected pins and run for N clock ticks.

2. DATA_SEG (Payload Transfer Segment): Transfer N bits between the TX/RX buffer and the pins at W width (1, 2, or 4 lanes)
A 10-byte payload (80 bits) is a single descriptor word (DATA_SEG
dir=TX, width=1, bits=80). The hardware Serializer/Deserializer automatically shifts all 80 bits, seamlessly pulling bytes from the buffer every 8 bits.

3. WAIT_SEG (Sync / Handshake Segment): Hold bus state until Pin[idx] == Level (or timeout). Used for I2C ACK/clock-stretching or UART start-bit detection.

4. CTRL_SEG (Frame Control/GPIO): The CTRL_SEG handles sequencing, frame loops, and host notification.  The CTRL_SEG can repeat a group of
descriptors N times, jump to an arbitrary descriptor or drive an arbitrary auxiliary GPIO pin.




## Configuration Definition
### CFG_PINMUX Definition

The PINMUX configuration determines the routing of the serial data pins, SCK (serial clock), and
CS_N (chip select) to the GPIO pins. SCK and CS_N can be assigned to any pin not used by the 
data pins. There are a maximum of 4 data pins, DATA0..3, which may be assigned to meet the 
protocols' data pin requirements. For example, SPI can use DATA0,DATA1 for MOSI,MISO. 
DATA0, DATA1, DATA2, and DATA3 must be adjacent, if used. In cases where there is a conflict
between SCK, CS_N and DATA pins, the SCK and CS_N assignment takes precedence. The software
should take care not to conflict DATA and SCK,CS_N signals.

This means all signal routings fit easily into one single 16-bit configuration word:

Bits:

| Reserved | CS_N  | SCLK | Reserved | CPOL | CPHA |DATA0 Base | DIR |
|----------|-------|------|----------|------|----- |---|-----|
| 15 14 13 | 12 11 10 | 9 8 7 | 6 |5 |4 | 3 2 1 | 0 |


   * CS_N (3 bits): Physical GPIO index (0…7) for Chip Select.
   * SCLK (3 bits): Physical GPIO index (0…7) for Clock.
   * CPOL (1 bit): 
      * 0: SCLK idles low (0), pulses High (1) during each active tick (SPI mode 0/1)
      * 1: SCLK idles high (1), pulses Low (0) during each active (SPI mode 2/3, I2C idle high)
   * CPHA (1 bit):
      * 0: Data is driven before the leading clock edge and sampled on the leading edge (SPI mode 0/2)
      * 1: Data is driven on the leading clock edge and sampled on the trailing edge (SPI mode 1/3)
   * DATA0 (3 bits): Physical GPIO index (0…7) for Data Lane 0.
   * DIR (1 bit): Shift direction (0=LSB first, 1=MSB first).

Example: A 4 data pin protocol with DATA0 starting at GPIO4, SCK at GPIO0, CS_N at GPIO1, LSB data.
PINMUX value: 0b000 001 000 000 100 0 => 0x0408


### CFG_CLK Definition

Bits: 

|[Integer prescaler]|  [ Fractional prescaler] |
|-------------------|--------------------------|
|15 14 13 12 11 10 9 8 | 7 6 5 4 3 2 1 0 | 

CFG_CLK is used to generate the protocol engine's execution step rate (engine
tick). An integer prescaler is held in bits 15:8 and a fractional prescaler 
in bits 7:0.  The exact values in each field depends on the system clock 
frequency supplied to the PE. 

A protocol's SCLK rate is generated by the PE's clock configuration. 
One baud "tick" is generated by the hardware clock generator and consists of a full SCLK period (rising and falling edge). This baud
rate or SCLK period is calcuated from the integer and fractional
prescaler values. Since the SCLK rates is generated by a synchronous
divider of the system clock, 2 rising edges of the system clock
are needed to generate the low and high phases of SCLK. Therefore,
the minimum integer prescaler value is 2 (enforced by the assembler).

An example clarifies the prescaler to generate the protocol clock frequency. Given a 20Mhz
system clock, generate a 115200 Hz baud rate frequency. 20Mhz/115200 =~ 173.61. So we need
an average divide ratio of 173.61. First set the integer prescaler to 0xAD (173). Now we need
to represent .61 on the fractional side. .61 x 256 = 156.16 which is rounded to 156 (0x9C).

You cannot divide a physical digital clock by 173.61 directly—clocks are discrete events; you can only delay by 173 whole cycles or 174 whole cycles.

The Solution: Time-Averaging
To get an average of 173.61, the hardware mostly counts to 173, but occasionally counts to 174 to make up the missing fraction:

61% of the time, the counter counts to 174.
39% of the time, the counter counts to 173.
Average Period=(0.61×174)+(0.39×173)=173.61 cycles

How the Hardware Does This Automatically
The fractional register holds 156 (which is 0.61×256).

Every time the engine emits a tick:

An 8-bit accumulator adds 156 to itself: acc = acc+156.
Because the accumulator is only 8 bits wide (max value 255), adding 156 causes it to overflow (carry) about 61% of the time.
If it does not overflow, the integer counter counts to 173.
If it does overflow (carry = 1), the integer counter counts to 173+1=174.
Result: Every baud tick is either 173 or 174 cycles apart, delivering the exact average baud rate of 115,200 over time with zero software intervention.

### CFG_PINS Definition

CFG_PINS determines the physical drive state of the GPIO pins. GPIOs may be configured as input, output, or open-drain pins.
In contrast, CFG_PINMUX determines the routing of signals to GPIO pins. 

Bits: 

|Pin 7| Pin 6| Pin 5| Pin 4| Pin 3| Pin 2| Pin 1| Pin 0 |
|-------|-------|-------|-------|-------|-------|-------|-------|
| 15 14 | 13 12 | 11 10 |  9  8 |  7  6 |  5  4 |  3  2 |  1  0 |


The Encoding Behavior

|Bits [1:0]	|Mode	   |Pad Driver Behavior (OE / Transistors)	|Typical Use Case |
|-----------|--------|--------------------------------------------|-----------------|
|00	|Input (High-Z)	|Output buffer completely disabled. Input line active.	|Standard inputs, MISO, RX lines|
|01	|Output Push-Pull,Tri-State if output disabled (OE=0)	|Actively drives both logic 0 (NMOS) and logic 1 (PMOS).	|High-speed clocks (SCK), MOSI, CS|
|10	|Open-Drain	      |Drives 0 actively; releases to High-Z for 1 (relies on pull-up).|	I2C (SDA/SCL), 1-Wire|
|11	|Reserved	|(Unused for now, or internal pull-up enabled)	|Future expansion |

Pins may be configured as inputs, driven outputs, or essentially 
bi-directional open-drain pins with internal pull-ups. 
Open-drain outputs driven to 0 force a 0 onto the pin and driven to 1
allow the pull-up to reach the 1 value as the pin pad remains in Hi-Z state.

Note that pins configured as OUT but that have their output drivers 
disabled (OE=0), are Hi-Z inputs and can be read. 


## Internal Registers

* TX_SR (8 bits): Byte-stream transmit shift register (loaded from TX_BUF[TX_PTR]).
* RX_SR (8 bits): Byte-stream receive shift register (flushed to RX_BUF[RX_PTR]).
* TX_PTR / RX_PTR (5 bits each): Byte indices (0..31) into the memory-mapped TX and RX buffers.
* SEG_PC (5 bits): Segment Descriptor pointer (0..31, corresponding to Words 0x00..0x1F).
* TICK_CNT (7 bits): Active segment tick counter (0..127).
* BIT_CNT (3 bits): Modulo-8 sub-byte bit counter (0..7) for DATA_SEG.
* LOOP_CNT (4 bits): Iteration counter (0..15) for JMP_CNT.



## Segment Descriptor Definition

### CONST_SEG
In a waveform/segment engine, CONST_SEG defines a static signal state held for a specified number of bit-periods (1 to N ticks). It is used for:

   * Preambles & Sync Words: e.g., your original example of 20 "ones", followed by 2 "zeros", followed by 10 "ones".
   
   * Framing Bits: UART Start bit (0 for 1 tick), Stop bits (1 for 1 or 2 ticks), I2C START/STOP setup/hold states, or JTAG TMS state sequences (like holding TMS=1 for 5 ticks to reset the TAP).

   * Chip Select Setup / Hold / Idle: Asserting CS_N = 0 before data begins, or holding CS_N = 1 between frames.

   * Dummy Clocks / Bus Turnaround: Running SCLK for N cycles while holding data pins in High-Z (DIR = 0), such as the 8 dummy clock cycles required in QSPI Fast Read before the flash chip starts driving data back.


| [15:14] | [13] | [12] | [11] | [10:7] | [6:0] |
| :--- | :--- | :--- | :--- | :--- | :--- |
| SEG_TYPE | CS_VAL | CLK_EN | OE | PIN_VAL[3:0] | TICKS |
| 00 (2b) | 1b | 1b | 1b | 4b (DATA3..0) |  7b(1..128 ticks) |

1. SEG_TYPE ([15:14] = 00):

   * Identifies this word as a Constant Waveform Segment (CONST_SEG).

2. CS_VAL ([13]):

   * The logic level driven onto the assigned CS_N pin during this entire segment (0 = Active/Low, 1 = Inactive/High).
   * Because it's part of the segment state, CS_N naturally stays low across multiple segments without you having to think about it.

3. CLK_EN ([12]):

   * 0 = Clock Idle: SCLK stays parked at its configured idle polarity (CPOL). Used for asynchronous protocols (UART start/stop bits), CS setup/hold delays, or I2C start/stop conditions.
   * 1 = Clock Active: The hardware clock generator automatically toggles SCLK once per tick for the duration of this segment!
      * Why this is awesome: If you want to send 20 clocked "ones" (or 5 clocked TMS=1 ticks for JTAG, or 8 dummy SCLK cycles for QSPI), you just set CLK_EN = 1 and TICKS = 20. One 16-bit word generates all 20 clock cycles automatically!

4. OE (Output Enable for DATA pins, [11]):

   * 1 = Drive DATA pins with PIN_VAL during this segment.
   * 0 = Tri-state (Hi-Z) DATA pins during this segment.
   * Why this is awesome: In QSPI or half-duplex protocols, when switching from transmitting a command to receiving data, there is usually a "dummy clock" turnaround phase where the master stops driving the data pins (OE = 0) while still pulsing SCLK (CLK_EN = 1) for 4 or 8 cycles. Setting OE = 0, CLK_EN = 1 handles bus turnaround and dummy clocks in a single descriptor!

5. PIN_VAL ([10:7]):

   * The constant value driven onto the DATA pins when OE = 1.
   * 4-bit PIN_VAL [10:7]
      * PIN_VAL directly sets all 4 data lanes (DATA[3:0])TICKS counts 1 to 128 ticks (encoded as TICKS + 1, so 0 = 1 tick, 127 = 128 ticks).

6. TICKS (7 bits):

   * How many baud/bit clock periods this segment lasts before the hardware advances to the next descriptor word (TICKS + 1 cycles, since a 0-tick segment is meaningless).
   
   * TICKS counts 1 to 128 ticks (encoded as TICKS + 1, so 0 = 1 tick, 127 = 128 ticks).

### Example Usage

```
"20 ones, followed by 2 zeros, followed by 10 ones (clocked continuously)"

 Descriptor 0: Drive 1 on DATA0, CS=0, Clock ON, for 20 ticks
CONST_SEG  CS=0  CLK=ON   OE=1  VAL=1  TICKS=20

; Descriptor 1: Drive 0 on DATA0, CS=0, Clock ON, for 2 ticks
CONST_SEG  CS=0  CLK=ON   OE=1  VAL=0  TICKS=2

; Descriptor 2: Drive 1 on DATA0, CS=0, Clock ON, for 10 ticks
CONST_SEG  CS=0  CLK=ON   OE=1  VAL=1  TICKS=10
```

```
QSPI Flash Read Turnaround (8 Dummy Clocks in Hi-Z)

; Release DATA[3:0] to Hi-Z (OE=0), keep CS=0, pulse SCLK for 8 ticks
CONST_SEG  CS=0  CLK=ON   OE=0  VAL=0  TICKS=8
```

```
Scenario 3: UART Start Bit & Stop Bit (No Clock)

; Start bit: Drive 0 on DATA0, Clock OFF, for 1 baud tick
CONST_SEG  CS=1  CLK=OFF  OE=1  VAL=0  TICKS=1

; (DATA_SEG 8 bits goes here)

; Stop bit: Drive 1 on DATA0, Clock OFF, for 1 baud tick
CONST_SEG  CS=1  CLK=OFF  OE=1  VAL=1  TICKS=1
```
### DATA_SEG

DATA_SEG is the workhorse that streams payload bits between the TX/RX
shift registers (and FIFOs) and the DATA[3:0] pins.
When the sequencer hits a DATA_SEG word, the hardware Serializer/Deserializer (SerDes) takes over for TICKS clock cycles.

   * On each tick, it shifts 1, 2, or 4 bits out of the TX shifter (TX_SR), or samples 1, 2, or 4 bits into the RX shifter (RX_SR)—or both simultaneously (for full-duplex protocols like standard 4-wire SPI or JTAG!).

   * FIFOs are byte-oriented streams, meaning the TX shifter and RX shifter send/receive bytes from/to the FIFO. The transfer for 8-bit
   bytes is natural. For bit widths greater than 8 bits, the shifters
   automatically load the next needed data from the 8-bit wide FIFOs.

| [15:14] | [13] | [12] | [11:10] | [9:8] | [7] | [6:0] |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SEG_TYPE | CS_VAL | CLK_EN | DIR_MODE | LANES | PIN_SEL | TICKS |
| 01 (2b) | 1b | 1b | 2b (RX, TX, TXRX) | 2b (1, 2, 4) | 1b (DATA0/1) or (DATA01/23) | 7b (1…128 ticks) |

1. SEG_TYPE ([15:14] = 01):

   * Identifies this word as a Data Payload Segment (DATA_SEG).

2. CS_VAL ([13]):

   * Identical position to CONST_SEG! Drives CS_N (0 or 1) during the data transfer.

3. CLK_EN ([12]):

   * Identical position to CONST_SEG!
   * 1 = Synchronous transfer (SCLK toggles automatically on every tick—SPI, QSPI, I2C data byte, JTAG).
   * 0 = Asynchronous transfer (SCLK stays idle while bits shift at the baud rate—UART TX/RX!).

4. DIR_MODE ([11:10]):

   * Controls the direction of the transfer and the output drivers (OE):
      * 00 = RX Only: Selected DATA pin(s) are inputs (OE = 0); sample pins into RX_SR on every tick. (e.g., UART RX, I2C Read byte, QSPI Read payload).
      * 01 = TX Only: Selected DATA pin(s) are outputs (OE = 1); shift TX_SR out to pins on every tick. Do not sample into RX_SR. (e.g., UART TX, SPI write-only command/address, QSPI Write).
      * 10 = Full-Duplex TX + RX: Drive TX data out on DATA0 (or DATA[1:0] when LANES=2) while simultaneously sampling RX data in on the pin(s) selected by PIN_SEL. (e.g., Standard 4-wire SPI full-duplex transfer!).
      * `11` = **JTAG Shift Mode (`JTAG`)**: Shifts `TX_SR` out on `DATA0` (`TDI`) and samples `DATA1` (`TDO`) into `RX_SR`, while automatically driving `DATA2` (`TMS`) according to `PIN_SEL`:
         * If `PIN_SEL = 0` (**Continue Shift**): Holds `DATA2` (`TMS`) at `0` for all `TICKS` cycles (used for the first chunks of multi-segment shifts >128 bits, keeping the TAP in `Shift-DR`/`Shift-IR`).
         * If `PIN_SEL = 1` (**End of Shift / Exit1**): Holds `DATA2` (`TMS`) at `0` for the first `TICKS - 1` cycles, and automatically drives `DATA2` (`TMS`) to `1` on the final tick (`TICK_CNT == 1`) so the JTAG TAP transitions to `Exit1-DR`/`Exit1-IR` on the last bit.

   * `NOTE:` Non-Active Lane Retention: 
   
      DATA_SEG only modifies the Output Enable (OE) and output levels of the specific DATA[3:0] lane(s) selected by DIR_MODE, LANES, and PIN_SEL. Any DATA lane not actively targeted by the current DATA_SEG retains its previous OE and driven state from the preceding segment (for example, allowing DATA0 / UART TX to remain driven high at idle 1 while DATA1 / UART RX executes an RX-only DATA_SEG).
5. LANES ([9:8]):

   * How many data pins are shifted in parallel on each tick:
      * 00 = 1-bit serial (DATA0 or DATA1, selected by PIN_SEL).
      * 01 = 2-bit Dual (DATA[1:0] or DATA[3:2], selected by PIN_SEL).
      * 10 = 4-bit Quad (DATA[3:0]).
      * (And because TICKS is the number of clock ticks, a DATA_SEG with LANES = Quad and TICKS = 64 transfers 64×4=256 bits=32 bytes in a single descriptor!)
   
   * _Note that when using multi-lane transfers, the higher-numbered DATA pins carry the higher-order bit of each transferred pair/nibble._ The CFG_PINMUX DIR settings (LSB/MSB) only affects the order of transfer of the pair or nibble 

6. PIN_SEL ([7]):

   * Symmetrically selects which physical data lane(s) are active for RX-only, TX-only, and Full-Duplex TXRX modes:
   * When LANES = 1-bit (00):
      * DIR_MODE = RX (00): PIN_SEL=0 samples RX from DATA0; PIN_SEL=1 samples RX from DATA1.
      * DIR_MODE = TX (01): PIN_SEL=0 shifts TX out on DATA0; PIN_SEL=1 shifts TX out on DATA1.
      * DIR_MODE = TXRX (10): Shifts TX out on DATA0, and samples RX from DATA0 (PIN_SEL=0) or DATA1 (PIN_SEL=1). This is a loopback mode when PIN_SEL=0 as the pin is read while being shifted out on the same pin.
   * When LANES = 2-bit (01):
      * DIR_MODE = RX (00): PIN_SEL=0 samples 2-bit RX from DATA[1:0]; PIN_SEL=1 samples 2-bit RX from DATA[3:2].
      * DIR_MODE = TX (01): PIN_SEL=0 shifts 2-bit TX out on DATA[1:0]; PIN_SEL=1 shifts 2-bit TX out on DATA[3:2].
      * DIR_MODE = TXRX (10): Shifts 2-bit TX out on DATA[1:0], and samples 2-bit RX from DATA[1:0] (PIN_SEL=0) or DATA[3:2] (PIN_SEL=1). PIN_SEL=0 is a loopback mode where the pins are read while being shifted out on the same pins.
   * When LANES = 4-bit (10):
      * Uses all 4 lanes DATA[3:0] (PIN_SEL is ignored).

| `LANES` | `DIR_MODE` | `PIN_SEL` | TX Pins Driven (`OE=1`) | RX Pins Sampled (`OE=0`) | Typical Use Case |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **1-bit (`00`)** | `RX` (`00`) | `0` | *(None)* | `DATA0` | Half-duplex 1-wire RX: I2C SDA, 3-wire SPI, 1-Wire |
| **1-bit (`00`)** | `RX` (`00`) | `1` | *(None)* | `DATA1` | Read-only 4-wire SPI (`MISO`), UART `RX` |
| **1-bit (`00`)** | `TX` (`01`) | `0` | `DATA0` | *(None)* | Half-duplex 1-wire TX, 4-wire SPI (`MOSI`), UART `TX` |
| **1-bit (`00`)** | `TX` (`01`) | `1` | `DATA1` | *(None)* | Auxiliary/secondary 1-bit TX channel on `DATA1` |
| **1-bit (`00`)** | `TXRX` (`10`) | `0` | `DATA0` | `DATA0` | 1-wire loopback / bidirectional open-drain bus monitor |
| **1-bit (`00`)** | `TXRX` (`10`) | `1` | `DATA0` | `DATA1` | Standard 4-wire full-duplex SPI (`MOSI`/`MISO`) |
| **1-bit (`00`)** | `JTAG` (`11`) | `0` | `DATA0` (`TDI`), `DATA2=0` (`TMS`) | `DATA1` (`TDO`) | JTAG multi-segment shift continue (`TMS=0` for all ticks) |
| **1-bit (`00`)** | `JTAG` (`11`) | `1` | `DATA0` (`TDI`), `DATA2=0->1` (`TMS`) | `DATA1` (`TDO`) | JTAG shift + auto-exit to `Exit1` (`TMS=1` on final tick) |
| **2-bit (`01`)** | `RX` (`00`) | `0` | *(None)* | `DATA[1:0]` | Dual SPI (`DSPI`) read on `IO[1:0]` |
| **2-bit (`01`)** | `RX` (`00`) | `1` | *(None)* | `DATA[3:2]` | Dual-channel RX on `DATA[3:2]` |
| **2-bit (`01`)** | `TX` (`01`) | `0` | `DATA[1:0]` | *(None)* | Dual SPI (`DSPI`) write on `IO[1:0]` |
| **2-bit (`01`)** | `TX` (`01`) | `1` | `DATA[3:2]` | *(None)* | Dual-channel TX on `DATA[3:2]` |
| **2-bit (`01`)** | `TXRX` (`10`) | `0` | `DATA[1:0]` | `DATA[1:0]` | 2-bit loopback / bus monitor |
| **2-bit (`01`)** | `TXRX` (`10`) | `1` | `DATA[1:0]` | `DATA[3:2]` | Full-duplex Dual-Lane SPI (2 Out on `D[1:0]`, 2 In on `D[3:2]`) |
| **4-bit (`10`)** | `RX` (`00`) | `X` | *(None)* | `DATA[3:0]` | Quad SPI (`QSPI`) read on `IO[3:0]` |
| **4-bit (`10`)** | `TX` (`01`) | `X` | `DATA[3:0]` | *(None)* | Quad SPI (`QSPI`) write on `IO[3:0]` |
| **4-bit (`10`)** | `TXRX` (`10`) | `X` | `DATA[3:0]` | `DATA[3:0]` | 4-bit loopback / bus monitor |

7. TICKS ([6:0]):

   * Identical position to CONST_SEG ([6:0])! Specifies 1 to 128 clock ticks (TICKS + 1).
   * Hardware bonus: Because CS_VAL ([13]), CLK_EN ([12]), and TICKS ([6:0]) are in the exact same bit positions in both CONST_SEG and DATA_SEG, the hardware decoder needs almost zero multiplexing logic!

### 8-bit Serialize Deserialize Operation

   * Internal 3-bit Bit Counter (BIT_CNT[2:0]):

   * At the start of DATA_SEG:
      * If TX is enabled, TX_SR[7:0] automatically loads 1 byte from TX_FIFO (stalling at the start of the segment if TX_FIFO is empty), and BIT_CNT resets to 0.
      * If RX is enabled, RX_SR[7:0] clears to 0x00.
   * On every tick (0 to TICKS):
      * Shifts 1, 2, or 4 bits (LANES) and increments BIT_CNT by 1, 2, or 4.
      * Mid-Segment Byte Boundary (BIT_CNT wraps past 7):
         * If RX is enabled: RX_SR automatically pushes its full byte to RX_FIFO.
         * If TX is enabled (and more ticks remain in this segment): TX_SR automatically pulls the next byte from TX_FIFO on the fly!

   * End of DATA_SEG (when TICKS completes):
      * If BIT_CNT != 0 (meaning a partial byte like 5 bits was shifted) and RX is enabled, RX_SR automatically pushes the partial byte to RX_FIFO!

   * **End of `DATA_SEG` (Partial Byte Alignment when `BIT_CNT != 0`):**
      * If `BIT_CNT != 0` (meaning a partial byte of $N < 8$ bits was received) and RX is enabled, `RX_SR` automatically flushes the partial byte to `RX_BUF`.
      * Because `RX_SR` is a physical shift register:
         * When `DIR = MSB` (`1`), incoming bits shift left into `RX_SR[0]`, so an $N$-bit partial byte is **LSB-aligned** in `RX_BUF` (occupying bits `[N-1 : 0]`, with upper bits `0`).
         * When `DIR = LSB` (`0`), incoming bits shift right into `RX_SR[7]`, so an $N$-bit partial byte is **MSB-aligned** in `RX_BUF` (occupying bits `[7 : 8-N]`, with lower bits `0`; the host can right-justify via `byte >> (8 - N)`).
### WAIT_SEG

Used when the protocol must wait for an external device to drive a pin to a specific state before continuing:

   * UART RX: Wait for Start bit (DATA1 == 0) with CLK_EN = 0.
   * I2C Clock Stretching: Wait for slave to release SCL high (SCLK == 1).
   * SPI Ready / Busy Pin: Wait for an external BUSY or DRDY pin (any GPIO[7:0]) to go low/high before clocking data.

WAIT_SEG shares the exact same top bits ([15:12]) as CONST_SEG and DATA_SEG:

| [15:14] | [13] | [12] | [11] | [10] | [9:7] | [6:0] |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| SEG_TYPE | CS_VAL | CLK_EN | OE | POL | PIN_IDX | TIMEOUT (or Reserved) |
| 10 (2b) | 1b | 1b | 1b | 1b (0 or 1) | 3b (GPIO 0..7) | 7b (0 = wait forever, or 1…127 max ticks) |

   * CS_VAL ([13]): Maintains CS_N state while waiting.
   * CLK_EN ([12]): Usually 0 (hold clock idle while waiting), or 1 if polling synchronous clocks.
   * OE ([11]): 0 = Release DATA pins to High-Z while waiting; 1 = Keep holding previous DATA pin levels while waiting.
   * POL ([10]): Target pin level to wait for (0 or 1). Polled on every system cycle to ensure phase alignment with the baud tick.
   * PIN_IDX ([9:7]): Physical GPIO[7:0] pin to monitor.
   * TIMEOUT ([6:0]): 0 = Wait indefinitely until GPIO[PIN_IDX] == POL. Non-zero = Maximum ticks to wait before advancing anyway (prevents bus lockups!).

   `NOTE:` Cycle-Accurate Edge Detection and Baud Alignment

   While in WAIT_SEG, the hardware polls GPIO[PIN_IDX] == POL on every system clock (sys_clk) cycle rather than waiting for a divided baud tick. The instant the target pin condition is met, the fractional baud divider is reset to Phase 0 (time zero) and the sequencer immediately advances to the next segment, phase-locking subsequent baud ticks to asynchronous external edges (such as a UART Start bit). (If TIMEOUT > 0, the timeout counter still decrements once per baud tick.)

### CTRL_SEG

The CTRL_SEG handles sequencing, frame loops, and host notification.
The CTRL_SEG can repeat a group of descriptors N times, jump to an arbitrary 
descriptor or drive an arbitrary auxiliary GPIO pin.


CTRL_OP = DONE(00),JMP_AL(01),JMP_CNT(10)
|[15:14] |	[13:12] |	[11] |	[10] | [9] |[8:5] |	[4:0] |
|---|---|---|---|---|---|---|
| SEG_TYPE |	CTRL_OP |	NOTIFY |	RST_TX_PTR |	RST_RX_PTR | COUNT | TARGET_ADDR |
| 11 (2b) |	2b	| 1b | 1b | 1b| 4b	|5b  |


   * DONE [NOTIFY] [RST_TX] [RST_RX] → CTRL_OP=00
      * Halts PE operation and asserts pe_done signal for 1 system cycle
      if NOTIFY is true (1). pe_done is not asserted if NOTIFY
      is false (0)
      * CS_N is deasserted on the first phase clock execution of DONE execution.
      * SCLK is driven to configured CPOL idle state on 
      the first phase clock of DONE execution.
      * Internal pe_done (if NOTIFY is true) is driven high for one system cycle after DONE execution cycle. 
      * If RST_TX, RST_RX == 1, reset TX_PTR, RX_PTR to 0.
      * COUNT and TARGET_ADDR fields are unused and must
      be zero
   * JMP_AL <target_addr> [NOTIFY] [RST_TX] [RST_RX] → CTRL_OP=01
      * Jumps to <target_addr> on next engine tick cycle, NOTIFY, if set, sets pe_done for 1 system cycle following the JMP_AL engine tick. 
      * <target_addr> valid address range is 4..31. It is
      invalid to jump to configuration addresses 0..3.
      * If RST_TX, RST_RX == 1, reset TX_PTR, RX_PTR to 0.
      * The COUNT field is unused and must be set to 0.
   * JMP_CNT <count>, <target_addr> [NOTIFY] [RST_TX] [RST_RX] → CTRL_OP=10
      * Jump to <target_addr> <count>+1 times.
      * <count>==0000 means jump to <target> 0000+1 times
      <count>==1111 means jump to <target> 15+1 (16) times. 
      * In source language, JMP_CNT 1,<target_addr> is encoded as COUNT==0000. JMP_CNT 0,<target_addr> is 
      invalid. JMP_CNT 17,<target_addr> is invalid. 
      Valid encoding values for COUNT or 0..15. Valid source
      <count> values are 1..16.
      * NOTIFY, if set, sets pe_done for 1 system cycle following after the final JMP_CNT segment iteration. 
      * If RST_TX, RST_RX == 1, reset TX_PTR, RX_PTR to 0.
      The pointers are reset for each iteration of the
      loop.  This implies that the buffer pointers remain
      fixed to 0 in a loop if RST_TX, RST_RX == 1.
      * If RST_TX, RST_RX == 0, pointers are incremented
      during the JMP_CNT engine tick cycle. Pointers
      wrap around modulo the FIFO length.

*  **NOTE `Consecutive NOTIFY on JMP_AL JMP_CNT and DONE will stretch the pe_done signal to 2 system cycles`**

CTRL_OP = GPIO_WR(11)
|[15:14] |	[13:12] | [11] | [10] |	[9:7]| [6:0] |
|---|---|---|---|---|---|
| SEG_TYPE |	CTRL_OP | OE |	PINVAL |	PINIDX | TICKS |
| 11 (2b) |	2b	| 1b | 1b | 3b	|7b  |


   * Directly sets or clears any physical GPIO[7:0] pins
   for TICK number of engine tick cycles. 
   * TICKS==0 means advance to the next segment immediately 
   * TICKS>0 insert TICKS number of engine ticks before advancing.
   * OE==1, Enable output driver on pin
   * OE==0, Put pin in HIZ (input) mode

## Macro Programming Language

See assembler manual.

### Configuration Header

TBD.

### Waveform Definition

TBD.


## Example Programs

TBD.

