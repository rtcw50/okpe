# Synthesis and Layout Plan

## Approach

With the logic design complete (python simulator and SystemVerilog model
matching), it is time to go though the steps required to get a GDS file for
submission. We also have an Tiny Tapeout demo board with the FPGA daughter to
further test the design. However, in order to detect any unexpected issues with
synthesis and physical design, I'm going to go through the Tiny Tapeout
hardening process first on my local host. This will reveal tooling issues and
allow a first look at synthesis and layout issues. Also, we should be able to
run the RTL tests on the gate-level model.

Once I'm satisfied that the hardening flow is solid, I'll return to the process
of generating the bitfile for the Tiny Tapeout demo/FPGA. I'll go through the
process of programming the FPGA and develop the MicroPython-based host code
that will be used to load OKPE with kernels and run the kernel on OKPE. As
usual, I'll start with the the simplest kernel -- outputting an SCLK to the
bidirectional io port on pin 0. I'll verify the output with a logic analyzer
(including checking the control signals on the OKPE output ports). Then I'll
move onto more complex kernels. For the target of the OKPE communication, I
plan to connect an Maixduino K210 device (also running MicroPython). This
Maixduino supports various serial connections. Most likely, I'll start with a
simple SPI connection where OKPE is the controller and the Maixduino is the
peripheral and try an exchange of bytes.

I'll capture a few screenshots for the documentation.

## Synthesis and Layout

Tiny Tapeout documents their hardening here:
 https://tinytapeout.com/guides/local-hardening/. 
 
Another useful site is the Tiny Tapeout github site:
https://github.com/TinyTapeout. Of interest here are the verilog
templates and the tt-micropython-firmware repositories. The firmware
repository contains the APIs which will be used to create the demo
board host code to load and run OKPE kernels. Additionally, the 
templates provide the base info for the synthesis and layout tools. 

As per the information at: 
https://blog.janestreet.com/protocol-emulator-asic-competition/#faq

**Process:** 
```
We’re targeting IHP’s 130nm CMOS5L process through our friends at Tiny Tapeout. Start with the Tiny Tapeout IHP Verilog template, which takes you from RTL to GDS. Its main branch now targets CMOS5L, so you no longer need the cmos5l branch. Set the tile size in info.yaml to 8x4.
```

## The factory-test Example

We'll go through the factory-test example given in the local-hardening site. 
My system is Ubuntu compatible Linux with the following:

   * Python 3.12.3
   * Docker version 29.1.3, build 29.1.3-0ubuntu3~24.04.2

The factory test example worked with very few issues, thus proving 
out the hardening flow described by the Tiny Tapeout documentation.


# Hardening the Actual Design

A few issues were encountered when the real OKPE design was put through the 
hardening flow. 

A couple of minor issues in the tb.sv file were exposed
during the gate-level synthesis. These were resolved as we found them.
'iverilog' is the Verilog simulator used for gate-level simulation versus
Verilog for the SystemVerilog. I simplified the Makefile to use iverilog.
Verilator is still available by using 'make SIM=Verilator'.

For the gate-level model we needed to include the sg13cmos5l standard
cell Verilog code. Refer to the test/Makefile for how this was done.

There were some instances in the test cases where I referred to specific
entities in the SystemVerilog model (e.g  dut.u_core.tx_buf and others). The
gate-level synthesis model has not such concept of those entities, so some
test code had to be re-written to only use the visible tt_bridge interface.
Specifically, the "backdoor" read and writes had to be converted to use the 
tt_bridge interfaces so that the RTL and gate-level models would function
properly. The tt_host_bridge.sv file change so re-hardening was necessary.

An error was found in the tt_host_bridge protocol. We added a new CMD_CTRL
encoding to allow the HOST_ADDR[4] bit to be set to allow all of the FIFO
RAM (32 bytes) to be accessed.

A minor timing closure failure was observed. Since our target is a 20Mhz
system clock rate, changing the clock to 50ns cycle time resolved the 
the timing closure (modified in info.yaml).

Some testing issues occurred during the ping-pong tests. We weren't able
to fill the unused half of the buffer fast enough. Reducing the baud rate
for some tests (LANES=4) resolved this.

Finally, during the ping-pong tests, the test itself was writing to the
PinBus while the reload was trying to take place (also writing the PinBus).
Rather than implement complicated bus locks, a Controller class was
created who owns the PinBus and can coordinate reads and writes to the
PinBus.

Making the fixes above allowed local hardening to complete without
errors. Then the github actions were debugged and the hardening flow
CI scripts (github workflow actions) now work with no errors.

# Hardening for the FPGA

The instructions at [FPGA ASIC simulator breakout](https://tinytapeout.com/guides/fpga-breakout/)
were followed to create the FPGA bitfile for the OKPE design.

Locally, this requires the installation of [OSS-CAD-Suite](https://github.com/YosysHQ/oss-cad-suite-build).
Follow the instructions: 'source <path_to_installation>/oss-cad-suite/environment'
Do the pip install requirements if not already done.

Do './tt/tt_fpga.py harden'

If you get an error like:
```
 ./tt/tt_fpga.py --help
Traceback (most recent call last):
  File "/home/jrusso/Documents/Projects/tt_example/factory-test/./tt/tt_fpga.py", line 42, in <module>
    from project import SCRIPT_DIR, Project
  File "/home/jrusso/Documents/Projects/tt_example/factory-test/tt/project.py", line 12, in <module>
    import chevron
ModuleNotFoundError: No module named 'chevron'
```
then there's a PYTHONPATH conflict between the oss-cad-suite/environment and the local
venv environment. To solve, just 'source .venv/bin/activate' and add oss-cad-suite/bin 
to your PATH variable. Don't run the <path_to_oss-cad-suite>/environment command.

Now that tt/tt_fpga.py harden is running, I get this error:


```
ERROR: Max frequency for clock 'clk$SB_IO_IN_$glb_clk': 7.35 MHz (FAIL at 12.00 MHz)

Info: Max delay <async>                       -> posedge clk$SB_IO_IN_$glb_clk: 112.69 ns
Info: Max delay posedge clk$SB_IO_IN_$glb_clk -> <async>                      : 32.92 ns
...
Info: Program finished normally.
2026-12-25 17:12:24,841 - tt_fpga    - ERROR    - placement failed
```

which I'm guessing is the frequency is too high for the FPGA.

Deepseek answered:

```
This is expected: the FPGA breakout is an iCE40UP5K, and its fabric is much slower than the IHP standard-cell ASIC. The max frequency report is 7.35 MHz, so the default 12 MHz constraint fails. The same long combinational path that just barely met 20 MHz on the ASIC (50 ns at the slow corner) becomes ~136 ns on the iCE40.

For FPGA bring-up, just lower the target clock. tt_fpga.py reads the TT_FPGA_FREQ environment variable (in MHz):

TT_FPGA_FREQ=7 ./tt/tt_fpga.py harden
```
I re-ran harden with 

```
TT_FPGA_FREQ=5 ./tt/tt_fpga.py harden
```

and will use

```
# configure the board to actually clock it at 5 MHz
./tt/tt_fpga.py configure --clockrate 5000000 --upload --name tt_um_rtcw50_okpe
```

The bin file was created in the build directory.






