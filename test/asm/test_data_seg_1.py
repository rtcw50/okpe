import os
import sys
import pytest

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_dasm import OKPEDisassembler

@pytest.mark.parametrize( "clk", [1,0,"ON","OFF"] )
@pytest.mark.parametrize( "cs",  [1,0] )
@pytest.mark.parametrize( "mode",  ["RX","TX","TXRX","JTAG"] )
@pytest.mark.parametrize( "lanes",  [1,2,4] )
@pytest.mark.parametrize( "pin_sel",  [0,1] )
# Just the legal edge cases for brevity
@pytest.mark.parametrize( "ticks",  [1, 128] )
def test_data_seg_1(clk, cs, mode, lanes, pin_sel, ticks):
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
    DATA_SEG  CLK={clk} CS={cs} MODE={mode} LANES={lanes} PIN_SEL={pin_sel} TICKS={ticks}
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
    ( "ticks"),
    [
        (0),
        (129)
    ],
    ids = ["TICKS0","TICKS129"]
)
def test_data_seg_2(ticks):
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
    DATA_SEG  CLK=1 CS=0 MODE=RX LANES=1 PIN_SEL=0 TICKS={ticks}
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