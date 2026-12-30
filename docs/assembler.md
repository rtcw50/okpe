
# OKPE Assembler Reference Manual (`okpe_asm.py`)

## 1. Overview

`okpe_asm.py` is a two-pass assembler for the **OKPE** Segment Descriptor Protocol Engine. It translates human-readable `.okpe` assembly files into 16-bit hexadecimal memory images (`.hex` suffix is the convention) that can be loaded directly into the OKPE Python simulator (`okpe_sim.py`) or synthesized hardware RAM via Verilog's `$readmemh()`.

### Command-Line Usage

```bash
# Assemble to stdout (with decoded comments)
python3 okpe_asm.py program.okpe

# Assemble to a .hex file
python3 okpe_asm.py program.okpe -o program.hex

# Assemble to a pure hex file (no // comments)
python3 okpe_asm.py program.okpe -o program.hex --no-comments
```

### API Usage
The assembler may be called from a python program.
```
from okpe_asm import OKPEAssembler

run(clk,cs,oe,val,ticks):
    prog = f"""
    CONST_SEG CLK={clk} CS={cs} OE={oe} VAL={val} TICKS={ticks}
    """
    asm = OKPEAssembler(show=True) ; show statements as they are assembled
    ram_image = asm.assemble(prog)
```

**Note** OKPEAssembler may be instantiated with show=True to print
statements to stdout as they are assembled. Sometimes useful for 
debugging. Default is show=False.



---

## 2. General Syntax Rules

* **Case Insensitivity:** All keywords, mnemonics, parameter names, label names, and macro names are case-insensitive (`const`, `CONST`, and `Const` are identical).
* **Comments:** Anything following `;`, `//`, or `#` to the end of the line is ignored as a comment.
* **Delimiters:** Arguments and `KEY=VALUE` pairs may be separated by spaces, commas, or both.
  * Example: `CONST CS=0, CLK=1, OE=1, VAL=1, TICKS=8` and `CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=8` are both valid.
* **Number Formats:** Integer values support decimal (`10`), hexadecimal (`0x0A`), and binary (`0b1010`) notation.
* **Boolean / Bit Values:** Binary parameters (`CS`, `CLK`, `OE`, `CPOL`, `CPHA`, `POL`, `VAL` in `GPIO_WR`) accept `0` / `OFF` or `1` / `ON` or `HIGH` / `LOW` or `TRUE` / `FALSE`. These is referred to as a \<bit-value\>.
* **Program Size Limit:** The OKPE descriptor memory holds a maximum of **32 words** (`Word 0x00` to `Word 0x1F`):
  * **Words `0x00 .. 0x03`:** 4-Word Boot Configuration Preamble.
  * **Words `0x04 .. 0x1F`:** Up to 28 executable Segment Descriptors.

---

## 3. Labels, Equates, User-Defined Macros

### 3.1 Labels
A label marks a word address (`0..31`) in the descriptor memory so it can be targeted by `GOTO` (`JMP_AL`) or `LOOP` (`JMP_CNT`).
* A label must be the first token on a line and end with a colon (`:`).
* Identifiers must start with a letter or underscore (`A-Z`, `_`) followed by alphanumeric characters or underscores.
* A label may sit on its own line or precede an instruction on the same line.

```text
frame_start:
    CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=8

byte_loop: DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8
    LOOP 4, byte_loop
```

### 3.2 Equates

Equates take the form of:
```
<symbol> EQU <value>
```
and are used to provide symbolic representations of constant values. They may
also be used as aliases for keywords.

In general, by convention only, equates should be prepended with _ to identify them
easily on the OKPE segment code.

   * Equates are _not_ recursively expanded. Only one level of substitution is performed.
   * Equate symbols can be any alphanumeric sequence of characters.
   * Equate symbols cannot be keywords.
   * Equates are not emitted to the instruction stream.
   * Equates do not appear in diassembled code
   * Equate substitution does occur in macros
   * Equates cannot be used as labels

Example: 

```
DIVIDER EQU 2
_FRAC_DIVIDER EQU 0
_DATA_VAL EQU 0b0001
_TICKS EQU 16
; Error GPIO2 is a keywords
;GPIO2 EQU 2

_MAXTIME EQU 100
_WAITPIN EQU 3
_TMS EQU GPIO2
_MOSTSIG EQU MSB
_NLANES EQU 1
_RECEIVE EQU RX
_CNT EQU 10
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=_DIVIDER FRAC=_FRAC_DIVIDER
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=_TMS CPOL=0 CPHA=0 DIR=_MOSTSIG
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    CONST_SEG CLK=ON CS=OFF OE=ON VAL=_DATA_VAL TICKS=_TICKS
    DATA CLK=ON CS=LOW MODE=_RECEIVE LANES=_NLANES PIN_SEL=0 TICKS=8
    WAIT CS=HIGH CLK=ON OE=TRUE POL=HIGH PIN=_WAITPIN TIMEOUT=_MAXTIME
    GPIO_WR
    LOOP _CNT, start_frame NOTIFY
    DONE
```




### 3.3 User-Defined Macros (`DEFINE` ... `ENDDEF`)
You can group any sequence of assembler statements into a reusable parameterless macro using `DEFINE <macro_name>` and `ENDDEF`.
* When `<macro_name>` is used as a statement in the program, the assembler substitutes the body of the macro verbatim before computing label addresses.
* Macros may invoke previously defined macros (nested expansion), but recursive macro invocations are prohibited.
* Reserved instruction keywords cannot be used as macro names.
* Labels may be used in macros, but must be prepended by '@', 
including at the reference point in LOOP and GOTO statements.

```text
DEFINE SPI_PREAMBLE
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=IN
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

DEFINE IMDONE
    DONE NOTIFY RST_TX RST_RX
ENDDEF

DEFINE SYNC_PATTERN
    CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=20
    CONST CS=0 CLK=1 OE=1 VAL=0 TICKS=2
    CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=10
    IMDONE
ENDDEF

DEFINE SEND_13
@SEND_13_LOOP:
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=1
    CONST CS=1 CLK=0 OE=1 VAL=1 TICKS=1
    LOOP 13,@SEND_13_LOOP
ENDDEF

; Invoke macros directly in the program:
SPI_PREAMBLE

start:
    SYNC_PATTERN
    DATA CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=80
    DONE NOTIFY RST_TX RST_RX
```
### 3.4 DC Directive (Define Constant)

An arbitrary word can be emitted into the configuration or instruction
stream with the DC directive.

* **`DC <uint16>`**: Emits any raw 16-bit constant (`0x0000 .. 0xFFFF`) directly into the output stream.


---

## 4. Boot Preamble Configuration Directives (Words `0x00 .. 0x03`)

When OKPE boots (or reconfigures), the hardware automatically loads the first 4 words of RAM (`0x00..0x03`) into its configuration registers before starting descriptor execution at Word `0x04`. You can define these 4 words using the dedicated configuration directives below or raw `DC` statements.

### 4.1 `CFG_CLK` (Word `0x00` — Baud Clock Divider)
Configures the 8-bit integer and 8-bit fractional clock divider.

**Syntax:**
```text
CFG_CLK INT=<2..255> FRAC=<0..255>
```
* **`INT`** *(optional, default=`2`)*: Integer divide ratio (`[15:8]`).
* **`FRAC`** *(optional, default=`0`)*: Fractional divide ratio (`[7:0]`), representing $\text{FRAC} / 256$.

**Example:**
```text
CFG_CLK INT=173 FRAC=156   ; Divide 20 MHz by 173.61 -> 115,200 Hz
```
```
CFG_CLK ;defaults in INT=2 FRAC=0
```

---

### 4.2 `CFG_PINS` (Word `0x01` — GPIO Pad Electrical Mode)
Configures the physical pad driver mode (2 bits per pin) for `GPIO0` through `GPIO7`.

**Syntax (Symbolic per-pin or raw 16-bit integer):**
```text
CFG_PINS [P0=<mode>] [P1=<mode>] ... [P7=<mode>] [DEFAULT=<mode>]
; or
CFG_PINS <uint16>
```
* **`P0` .. `P7`** (or **`GPIO0` .. `GPIO7`**): Sets the mode for a specific pin:
  * `IN` or `HIZ` (`00`): Input only (output buffer disabled / High-Z).
  * `OUT` or `PP` or `IO` (`01`): Push-Pull output (drives both `0` and `1`) or 
  tri-state inputs if the output driver is disabled (OE=0). 
  * `OD` (`10`): Open-Drain bidirectional pad (drives `0` actively; releases to High-Z on `1`).
  * `RSVD` (`11`): Reserved.
* **`DEFAULT`** *(optional, default=`IN`)*: Mode assigned to any pin not explicitly listed.

**Example:**
```text
CFG_PINS P0=OUT P1=OUT P2=OUT P3=IN DEFAULT=IN
CFG_PINS P0=OD P1=OD DEFAULT=IN   ; I2C open-drain on GPIO0 and GPIO1
```

---

### 4.3 `CFG_PINMUX` (Word `0x02` — Signal Routing, Clock Mode & Shift Order)
Routes `CS_N`, `SCLK`, and the `DATA[3:0]` bus to physical GPIO pins, and configures clock polarity/phase and bit shift order.

**Syntax:**
```text
;<bit-value> == 1|0|HIGH|LOW|TRUE|FALSE
CFG_PINMUX CS=<pin> SCLK=<pin> DATA0=<pin> [CPOL=<bit-value>] [CPHA=<bit-value>] [DIR=<1|0|MSB|LSB>]
```
* **`CS`** (or **`CS_N`**): Physical pin (`0..7` or `GPIO0..GPIO7`) for Chip Select (`[12:10]`).
* **`SCLK`** (or **`SCK`**): Physical pin (`0..7` or `GPIO0..GPIO7`) for Serial Clock (`[9:7]`). Must not collide with `CS`.
* **`DATA0`**: Base physical pin (`0..7` or `GPIO0..GPIO7`) for Data Lane 0 (`[3:1]`). Multi-lane modes use adjacent pins (`DATA1 = DATA0 + 1`, etc.).
* **`CPOL`** *(optional, default=`0`)*: Clock idle polarity (`0` = idles low, `1` = idles high) (`[5]`).
* **`CPHA`** *(optional, default=`0`)*: Clock phase (`0` = sample on leading edge / shift on trailing edge; `1` = drive on leading edge / sample on trailing edge) (`[4]`).
* **`DIR`** *(optional, default=`MSB`)*: Shift direction (`MSB` / `1` = MSB-first, `LSB` / `0` = LSB-first) (`[0]`).

**Example:**
```text
CFG_PINMUX SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
```

---

### 4.4 `CFG_RESERVED` (Word `0x03`) 
* **`CFG_RESERVED [<uint16>]`**: Emits the 4th preamble word (defaults to `0x0000`).

```text
CFG_RESERVED 0x0000
```

---

## 5. Executable Segment Descriptors (Words `0x04 .. 0x1F`)

### 5.1 `CONST` / `CONST_SEG` (Constant Waveform Segment — `SEG_TYPE = 00`)
Drives a static 4-bit pattern onto `DATA[3:0]` (or tri-states `DATA[3:0]`) for `TICKS` baud periods, with the hardware clock generator either enabled or parked idle.

**Syntax:**
```text
;<bit-value> == 1|0|HIGH|LOW|TRUE|FALSE
CONST CS=<bit-value> CLK=<bit-value> OE=<bit-value> VAL=<0..15> TICKS=<1..128>
```
*(All 5 parameters are required.)*

| Parameter | Bits | Description |
| :--- | :---: | :--- |
| **`CS`** | `[13]` | `CS_N` pin output level during this segment (`0` = active low, `1` = inactive high). |
| **`CLK`** | `[12]` | `1`/`ON` = Toggle `SCLK` automatically every tick; `0`/`OFF` = Hold `SCLK` at `CPOL`. |
| **`OE`** | `[11]` | `1`/`ON` = Drive `VAL` onto `DATA[3:0]`; `0`/`OFF` = Tri-state `DATA[3:0]` (High-Z). |
| **`VAL`** | `[10:7]` | 4-bit constant value (`0..15` / `0x0..0xF`) driven onto `DATA[3:0]` when `OE=1`. |
| **`TICKS`** | `[6:0]` | Duration in baud ticks (`1..128`, encoded in hardware as `TICKS - 1`). |

**Examples:**
```text
; Send 20 clocked '1's on DATA0 with CS=0
CONST CS=0 CLK=1 OE=1 VAL=1 TICKS=20

; 8 dummy clock cycles with DATA[3:0] in High-Z (QSPI turnaround)
CONST CS=0 CLK=1 OE=0 VAL=0 TICKS=8

; UART Start bit (DATA0=0, Clock OFF, 1 baud tick)
CONST CS=1 CLK=0 OE=1 VAL=0 TICKS=1
```

---

### 5.2 `DATA` / `DATA_SEG` (Payload Transfer Segment — `SEG_TYPE = 01`)
Activates the autonomous 8-bit Byte-Stream SerDes for `TICKS` clock cycles, shifting `1`, `2`, or `4` bits per tick between the memory-mapped `TX_BUF` / `RX_BUF` and the `DATA[3:0]` pins.

**Syntax:**
```text
;<bit-value> == 1|0|HIGH|LOW|TRUE|FALSE
DATA CS=<bit-value> CLK=<bit-value> MODE=<RX|TX|TXRX|JTAG> LANES=<1|2|4> PIN_SEL=<0|1> TICKS=<1..128>
```
*(All 6 parameters are required.)*

| Parameter | Bits | Description |
| :--- | :---: | :--- |
| **`CS`** | `[13]` | `CS_N` pin output level during this segment (`0` or `1`). |
| **`CLK`** | `[12]` | `1`/`ON` = Synchronous (`SCLK` toggles every tick); `0`/`OFF` = Asynchronous (UART). |
| **`MODE`** | `[11:10]` | `RX` (`00`): Input only.<br>`TX` (`01`): Output only.<br>`TXRX` (`10`): Full-duplex simultaneous TX and RX.<br>`JTAG` (`11`): TX on `DATA0` (`TDI`), RX on `DATA1` (`TDO`), drives `DATA2` (`TMS`) per `PIN_SEL`. |
| **`LANES`** | `[9:8]` | Number of bits shifted per tick: `1` (`00`), `2` (`01`), or `4` (`10`). |
| **`PIN_SEL`** | `[7]` | Selects active data pin(s) or JTAG `TMS` exit behavior:<br>• When `MODE=JTAG`: `0` = hold `DATA2` (`TMS`) at `0` for all ticks (continue shift); `1` = hold `DATA2` (`TMS`) at `0` and drive `1` on final tick (auto-exit to `Exit1-DR`/`IR`).<br>• When `LANES=1` (`RX`/`TX`/`TXRX`): `0` = `DATA0`, `1` = `DATA1` (for `TXRX`, TX is `DATA0` and `PIN_SEL` selects RX).<br>• When `LANES=2` (`RX`/`TX`/`TXRX`): `0` = `DATA[1:0]`, `1` = `DATA[3:2]` (for `TXRX`, TX is `DATA[1:0]` and `PIN_SEL` selects RX).<br>• When `LANES=4`: set to `0` (`DATA[3:0]`). |
| **`TICKS`** | `[6:0]` | Number of clock ticks (`1..128`, encoded as `TICKS - 1`). Total bits transferred = `TICKS * LANES`. |

**Examples:**
```text
; Standard 4-wire full-duplex SPI (1 byte = 8 ticks, MOSI=DATA0, MISO=DATA1)
DATA CS=0 CLK=1 MODE=TXRX LANES=1 PIN_SEL=1 TICKS=8

; QSPI 32-byte payload read (256 bits across 4 lanes = 64 ticks)
DATA CS=0 CLK=1 MODE=RX LANES=4 PIN_SEL=0 TICKS=64

; JTAG 32-bit Shift-DR with automatic TMS=1 transition to Exit1-DR on the 32nd bit
DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=32

; JTAG 200-bit Shift-DR (128 bits with TMS=0 continue, followed by 72 bits with TMS=1 on final bit)
DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=0 TICKS=128
DATA CS=0 CLK=1 MODE=JTAG LANES=1 PIN_SEL=1 TICKS=72
```

---

### 5.3 `WAIT` / `WAIT_SEG` (Synchronization Segment — `SEG_TYPE = 10`)
Stalls descriptor execution until a specified physical GPIO pin reaches the target logic level `POL`, or until an optional `TIMEOUT` expires.

**Syntax:**
```text
;<bit-value> == 1|0|HIGH|LOW|TRUE|FALSE
WAIT CS=<bit-value> CLK=<bit-value> OE=<bit-value> POL=<bit-value> PIN=<0..7|GPIO0..7> TIMEOUT=<0..127>
```
*(All 6 parameters are required.)*

| Parameter | Bits | Description |
| :--- | :---: | :--- |
| **`CS`** | `[13]` | `CS_N` pin level maintained while waiting (`0` or `1`). |
| **`CLK`** | `[12]` | `0` = Hold `SCLK` idle while waiting; `1` = Toggle `SCLK` while waiting. |
| **`OE`** | `[11]` | `0` = Tri-state `DATA[3:0]` while waiting; `1` = Maintain previous `DATA[3:0]` drive state. |
| **`POL`** | `[10]` | Target logic level to wait for (`0` or `1`). |
| **`PIN`** | `[9:7]` | Physical GPIO pin (`0..7` or `GPIO0..GPIO7`) to monitor. |
| **`TIMEOUT`** | `[6:0]` | `0` = Wait indefinitely until `GPIO[PIN] == POL`.<br>`1..127` = Maximum baud ticks to wait before advancing to the next descriptor. |

**Example:**
```text
; UART RX: Wait indefinitely for Start bit (GPIO3 == 0)
WAIT CS=1 CLK=0 OE=0 POL=0 PIN=GPIO3 TIMEOUT=0
```

---

## 6. Control Segment Descriptors (`SEG_TYPE = 11`)

The four control operations (`CTRL_OP = 00, 01, 10, 11`) manage frame completion, branching, counted loops, and direct auxiliary GPIO writes.

### 6.1 `DONE` (End of Frame / Halt — `CTRL_OP = 00`)
Halts the sequencer and returns the hardware FSM to `IDLE` until the host triggers `GO` again.

**Syntax:**
```text
DONE [NOTIFY] [RST_TX] [RST_RX]
```
* **`NOTIFY`** *(optional)*: Pulses the hardware `pe_done` interrupt/status strobe for 1 system clock cycle (`[11]`). If omitted, the engine halts silently.
* **`RST_TX`** *(optional)*: Resets the transmit buffer byte pointer (`TX_PTR = 0`) (`[10]`).
* **`RST_RX`** *(optional)*: Resets the receive buffer byte pointer (`RX_PTR = 0`) (`[9]`).

**Examples:**
```text
DONE                        ; Halt silently without resetting buffer pointers
DONE NOTIFY RST_TX RST_RX   ; Pulse pe_done and reset both TX_PTR and RX_PTR to 0
```

---

### 6.2 `GOTO` / `JMP_AL` (Unconditional Branch — `CTRL_OP = 01`)
Jumps unconditionally to the target descriptor word address or label (`0..31`).

**Syntax:**
```text
GOTO <target_label_or_addr> [NOTIFY] [RST_TX] [RST_RX]
```
* **`<target_label_or_addr>`**: Label name or word address (`0..31`) (`[4:0]`).
* **`NOTIFY`** *(optional)*: Pulses `pe_done` for 1 cycle when the branch is taken (`[11]`).
* **`RST_TX`** *(optional)*: Resets `TX_PTR = 0` (`[10]`).
* **`RST_RX`** *(optional)*: Resets `RX_PTR = 0` (`[9]`).

**Example:**
```text
GOTO start_frame NOTIFY RST_RX
```

---

### 6.3 `LOOP` / `JMP_CNT` (Counted Loop — `CTRL_OP = 10`)
Loops back to `<target_label_or_addr>` `<count>` times (`1..16` branches), then falls through to the next descriptor.

**Syntax:**
```text
LOOP <count>, <target_label_or_addr> [NOTIFY] [RST_TX] [RST_RX]
```
* **`<count>`**: Number of times to branch back (`1..16`, encoded in hardware as `COUNT - 1` in `[8:5]`). Note: A loop with `<count> = 3` executes the body 1 initial time + 3 loop branches = 4 passes total, or `<count>` countdown iterations depending on loop entry.
* **`<target_label_or_addr>`**: Label name or word address (`0..31`) (`[4:0]`).
* **`RST_TX` / `RST_RX`** *(optional)*: Resets `TX_PTR` / `RX_PTR` to `0` on **every** iteration of the loop (`[10:9]`).
* **`NOTIFY`** *(optional)*: Pulses `pe_done` **once** when the final iteration of the loop finishes (`[11]`).

**Example:**
```text
byte_xfer:
    DATA  CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8
    WAIT  CS=0 CLK=0 OE=0 POL=0 PIN=GPIO2 TIMEOUT=10
    LOOP  4, byte_xfer NOTIFY RST_RX
```

---

### 6.4 `GPIO_WR` (Direct Auxiliary GPIO Write — `CTRL_OP = 11`)
Directly sets the output enable (`OE`) and output value (`VAL`) of any physical `GPIO[7:0]` pin (for secondary chip selects, display `D/CX` lines, or reset lines) and optionally delays for `TICKS` baud cycles.

**Syntax:**
```text
;<bit-value> == 1|0|HIGH|LOW|TRUE|FALSE
GPIO_WR PIN=<0..7|GPIO0..7> VAL=<bit-value> OE=<bit-value> TICKS=<0..127>
```
*(All 4 parameters are required.)*

| Parameter | Bits | Description |
| :--- | :---: | :--- |
| **`OE`** | `[11]` | `1` = Enable output driver on `GPIO[PIN]`; `0` = Disable output driver (High-Z). |
| **`VAL`** | `[10]` | Logic level (`0` or `1`) to drive when `OE=1`. |
| **`PIN`** | `[9:7]` | Physical GPIO pin index (`0..7` or `GPIO0..GPIO7`). |
| **`TICKS`** | `[6:0]` | Number of baud ticks to hold before advancing (`0` = immediate / 0 delay ticks; `1..127` = wait ticks). |

**Example:**
```text
; Assert secondary Chip Select on GPIO6 (drive low) and wait 1 tick setup time
GPIO_WR PIN=GPIO6 VAL=0 OE=1 TICKS=1
```

---

## 7. Complete Program Example

```text
; =============================================================================
; QSPI Flash Fast Read (0xEB):
;   1. 8-bit Command on DATA0 (1 lane, 8 ticks)
;   2. 24-bit Address on DATA[3:0] (4 lanes, 6 ticks)
;   3. 8 Dummy Clocks with DATA[3:0] in High-Z
;   4. Read 32 Bytes (256 bits) on DATA[3:0] (4 lanes, 64 ticks)
; =============================================================================

_SPI_CLK EQU GPIO0
_SPI_CS EQU GPIO1
_SPI_DATA0 EQU GPIO2
DEFINE QSPI_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=OUT P4=OUT P5=OUT DEFAULT=IN
    CFG_PINMUX   SCLK=_SPI_CLK CS=_SPI_CS DATA0=_SPI_DATA2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

QSPI_CONFIG

qspi_fast_read:
    DATA   CS=0 CLK=1 MODE=TX LANES=1 PIN_SEL=0 TICKS=8    ; 8-bit Cmd
    DATA   CS=0 CLK=1 MODE=TX LANES=4 PIN_SEL=0 TICKS=6    ; 24-bit Addr
    CONST  CS=0 CLK=1 OE=0    VAL=0            TICKS=8    ; 8 Dummy Clocks (Hi-Z)
    DATA   CS=0 CLK=1 MODE=RX LANES=4 PIN_SEL=0 TICKS=64   ; Read 32 Bytes
    CONST  CS=1 CLK=0 OE=0    VAL=0            TICKS=1    ; Deassert CS_N
    DONE   NOTIFY RST_TX RST_RX
```

## 8.  Useful Macros

The following list some useful macros that help in understanding OKPE

###  RESET_RX_PTR

OKPE's internal receive pointer (RX_PTR) or transmit pointer (TX_PTR) can be reset with the DONE control segment. DONE, however, halts the OKPE machinery and puts it in the idle state. To reset RX_PTR or TX_PTR, one can use a GOTO (JMP_AL) segment to the next segment. Recall that GOTO or JMP_AL is a zero cycle jump due to prefetching if the jump is to waveform generating segment (DATA_SEG or CONST_SEG). After partial shifts into RX or out of TX, the shift registers are flushed, but the RX_PTR and TX_PTR remain incremented. The following macro resets RX_PTR with zero cycle overhead.

```
DEFINE RESET_RX_PTR
    GOTO @NEXTSEG RST_RX
@NEXTSEG
ENDDEF
```


