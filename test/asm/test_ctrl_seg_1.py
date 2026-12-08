import os
import sys
import pytest

sys.path.append("..")
sys.path.append("../../simasm")

from okpe_asm import OKPE2Assembler
from okpe_dasm import OKPEDisassembler

@pytest.mark.parametrize( "operation", ["DONE"] )
@pytest.mark.parametrize( "notify",  ["NOTIFY", ""] )
@pytest.mark.parametrize( "rst_tx",  ["RST_TX", ""] )
@pytest.mark.parametrize( "rst_rx",  ["RST_RX", ""] )
def test_ctrl_seg_1(operation, notify, rst_tx, rst_rx):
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
    {operation} {notify} {rst_tx} {rst_rx}
    """

    asm = OKPE2Assembler()
    dasm = OKPEDisassembler()
    ram_image1 = asm.assemble(prog)
    dasm_src = dasm.disassemble(ram_image1)
    ram_image2 = asm.assemble("\n".join(dasm_src))

    assert ram_image1 == ram_image2,"Error: asm and dasm do not match!"
    
    print("\n[TEST PASSED] OKPE asm test  successfully completed")
    asm.reset()  # Reset the assembler state for the next test


@pytest.mark.parametrize( "operation", ["GOTO", "JMP_AL"] )
@pytest.mark.parametrize( "notify",  ["NOTIFY", ""] )
@pytest.mark.parametrize( "rst_tx",  ["RST_TX", ""] )
@pytest.mark.parametrize( "rst_rx",  ["RST_RX", ""] )
def test_ctrl_seg_2(operation, notify, rst_tx, rst_rx):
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
    {operation} start_frame {notify} {rst_tx} {rst_rx} 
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

@pytest.mark.parametrize( "operation", ["LOOP", "JMP_CNT"] )
@pytest.mark.parametrize( "count", [1, 16] )
@pytest.mark.parametrize( "notify",  ["NOTIFY", ""] )
@pytest.mark.parametrize( "rst_tx",  ["RST_TX", ""] )
@pytest.mark.parametrize( "rst_rx",  ["RST_RX", ""] )
def test_ctrl_seg_3(operation, count, notify, rst_tx, rst_rx):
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
    {operation} {count},start_frame {notify} {rst_tx} {rst_rx} 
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

@pytest.mark.parametrize( "count", [0, 17] )
def test_ctrl_seg_3_1(count):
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
    LOOP {count},start_frame 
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


@pytest.mark.parametrize( "operation", ["GPIO_WR"] )
@pytest.mark.parametrize("pin",  
                            [ 0,1,2,3,4,5,6,7,
                             "GPIO0", "GPIO1", "GPIO2", "GPIO3",
                             "GPIO4", "GPIO5", "GPIO6", "GPIO7" 
                            ] 
                         )
@pytest.mark.parametrize( "val",  [0,1] )
@pytest.mark.parametrize( "oe",  [0,1] )
@pytest.mark.parametrize( "ticks",  [0,127] )
def test_ctrl_seg_4(operation, pin, val, oe, ticks):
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
    {operation} PIN={pin} VAL={val} OE={oe} TICKS={ticks} 
    DONE
    """
    asm = OKPE2Assembler(show=False)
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
        (128)
    ],
    ids = ["TICKS128"]
)
def test_data_seg_4_1(ticks):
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
    GPIO_WR PIN=1 VAL=0 OE=1 TICKS={ticks} 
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