import os
import sys
import pytest

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_dasm import OKPEDisassembler

@pytest.mark.parametrize( "clk", [1,0,"ON","OFF"] )
@pytest.mark.parametrize( "cs",  [1,0] )
@pytest.mark.parametrize( "oe",  [1,0,"ON","OFF"] )
@pytest.mark.parametrize( "val",  list(range(0, 16)) )
# Just the legal edge cases for brevity
@pytest.mark.parametrize( "ticks",  [1, 128] )
def test_const_seg_1(clk, cs, oe, val, ticks):
    prog = f"""
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    CONST_SEG CLK={clk} CS={cs} OE={oe} VAL={val} TICKS={ticks}
    DONE
    """

    asm = OKPE2Assembler()
    dasm = OKPEDisassembler()
    ram_image1 = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image1)
    ram_image2 = asm.assemble("\n".join(dasm_src))

    assert ram_image1 == ram_image2,"Error: asm and dasm do not match!"
    
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test


@pytest.mark.parametrize(
    ("val", "ticks"),
    [
        (16,1),
        (0,0),
        (0,129)
    ],
    ids = ["VAL16","TICKS0","TICKS129"]
)
#def test_const_seg_2(val, ticks):
def test_const_seg_2(val, ticks):
    prog = f"""
DEFINE SPI_BOOT_CONFIG
    CFG_CLK      INT=2 FRAC=0
    CFG_PINS     P0=OUT P1=OUT P2=OUT P3=HIZ
    CFG_PINMUX   SCLK=GPIO0 CS=GPIO1 DATA0=GPIO2 CPOL=0 CPHA=0 DIR=MSB
    CFG_RESERVED 0x0000
ENDDEF

; Program starts here (Word 0x00)
SPI_BOOT_CONFIG

start_frame:
    CONST_SEG CLK=0 CS=1 OE=1 VAL={val} TICKS={ticks}
    DONE
    """

    asm = OKPE2Assembler()
    return_val = 0
    try: 
        ram_image1 = asm.assemble(prog)
    except:
        return_val = 1


    # Expect the exception to be thrown, therefore asm failed 
    # as expected 
    assert return_val == 1,"Failed: Unexpected successful assemble call"
    
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test