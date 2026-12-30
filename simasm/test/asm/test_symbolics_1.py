import os
import sys
import pytest

sys.path.append("../..")

from okpe_asm import OKPEAssembler
from okpe_dasm import OKPEDisassembler

def test_symoblic_1():
    prog = f"""
_DIVIDER EQU 2
_FRAC_DIVIDER EQU 0
_DATA_VAL EQU 0b0001
_TICKS EQU 16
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
    LOOP _CNT, start_frame NOTIFY
    DONE
    """

    asm = OKPEAssembler(show=True)
    dasm = OKPEDisassembler()
    ram_image1 = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image1)
    ram_image2 = asm.assemble("\n".join(dasm_src))

    assert ram_image1 == ram_image2,"Error: asm and dasm do not match!"
    
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.xfail(reason="keyword usage", strict=True)
def test_symoblic_2():
    prog = f"""
_DIVIDER EQU 2
_FRAC_DIVIDER EQU 0
_DATA_VAL EQU 0b0001
_TICKS EQU 16
GPIO1 EQU 1
_TMS EQU GPIO2
_MOSTSIG EQU MSB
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
    DONE
    """

    asm = OKPEAssembler()
    dasm = OKPEDisassembler()
    ram_image1 = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image1)
    ram_image2 = asm.assemble("\n".join(dasm_src))

    assert ram_image1 == ram_image2,"Error: asm and dasm do not match!"
    
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test

@pytest.mark.xfail(reason="symbol redefined", strict=True)
def test_symoblic_3():
    prog = f"""
_DIVIDER EQU 2
_FRAC_DIVIDER EQU 0
_DATA_VAL EQU 0b0001
_TICKS EQU 16
GPIO1 EQU 1
_TMS EQU GPIO2
_MOSTSIG EQU MSB
_DIVIDER EQU 3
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
    DONE
    """

    asm = OKPEAssembler()
    dasm = OKPEDisassembler()
    ram_image1 = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image1)
    ram_image2 = asm.assemble("\n".join(dasm_src))

    assert ram_image1 == ram_image2,"Error: asm and dasm do not match!"
    
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test
