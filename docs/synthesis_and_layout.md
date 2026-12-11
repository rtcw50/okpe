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

### Steps

   * Clone factory-test

