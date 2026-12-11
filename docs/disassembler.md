
# OKPE2 Disassembler Reference Manual (`okpe_dasm.py`)

## 1. Overview

`okpe_dasm.py` is a disassembler for the **OKPE2** Segment Descriptor Protocol Engine assembler output files. It disassembles OKPE .hex files into OKPE source text which can be reassembled if desired. 

When invoked without arguments, okpe_dasm.py prints:
```
Usage: okpe_dasm.py <file> [-o <ofile>] [-print-addr] [-addr <addr>] [-count <count>]
```

   * file:  input file from okpe_asm.py
   * -o ofile: output file, stdout if not given
   * -print-addr: print the addresses of the segments
   * -addr: start disasm at \<addr>
   * -count: disasm \<count> segments

### Command-Line Usage

```bash
# Disassemble to stdout
python3 okpe_dasm.py program.hex

# Disassemble to a  file
python3 okpe_dasm.py program.hex -o program.okpe

# Disassemble to a file at address 0x6 for 2 segments
python3 okpe_dasm.py program.hex -o program.okpe -addr 0x6 -count 2

```

### API Usage
The assembler may be called from a python program.
```
from okpe_asm import OKPE2Assembler
from okpe_asm import OKPEDisassembler

run(clk,cs,oe,val,ticks):
    prog = f"""
    CONST_SEG CLK={clk} CS={cs} OE={oe} VAL={val} TICKS={ticks}
    """
    asm = OKPE2Assembler() 
    dasm = OKPEDisassembler
    ram_image = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image)
    # reassemble
    ram_image2 = asm.assemble("\n".join(dasm_src))
```
