# OKPE 
**OK** **P**rotocol **E**ngine: an general purpose, programmable serial protocol engine.
Its not great, its OK.

# Introduction

OKPE is an experimental hardware design of a generic serial protocol engine. 
That is, we're designing an ASIC or a module that can be an SPI, I2C, CAN, or 
other serial peripheral by means of a programmable device. Initially, I 
targeted a device with 8 GPIO pins. The engine will consist of one independent 
generator, but architected such that additional GPIO pins and protocol engines 
could be added in the future. 

This is a second iteration of OKPE. The first iteration was abandoned after 
discovering that it borrowed too heavily from prior art defined by Raspberry PI PIO design. 
Working with Gemini 3.8 Flash LLM, we found it duplicated many of PIO's 
patent protected ideas.  So OKPE is a new design, with LLM suggested changes
to avoid PIO patents (it has not been reviewed by any legal authority, however).

The design represents protocols as a series of segment descriptors. Each
descriptor will represent some portion of the protocol signalling requirements.
It uses byte-addressable FIFOs and 8-bit shift registers for serialization/
de-serialization. More details are presented in the architecture reference
manual.

A goal is to be small: 1K to 2K gates, excluding memory. 

A bit about the used of LLMs in the design of OKPE. Gemini 3.8 Flash and Gemini Argon 4 were mainly
used to assist in the design. After discarding ideas that too closely resembled
Raspberry PI's PIO design and presented by Gemini with choices that avoided possible
patent infringement, I chose an architecture consisting of 16-bit 
descriptor (instruction) words and byte-addressable FIFOs and 8-bit shift
registers to handle the serialization and de-serialization of data.
This was very much a collaborative effort between the human programmer (me)
and the AI models. After the initial discussions, I constructed an architecture
specification manually. I allowed the model to generate a python simulator and,
eventually, the SystemVerilog code from the python simulator. The model generated
the assembler and disassembler. In all cases, my role was to guide the model,
suggest usability improvements, suggest ideas for feature improvement, and descriptor word 
encoding improvements. Nearly all the tests were manually written. Some assistance from 
the model was used to debug the tests. Most of the peripheral models were manually 
written.


# Development Process 

Here's the process flow followed:

* Phase 1: Architecture Definition 
     * Write architecture document
     * Define segment semantics and system operation (Define 16-bit encoding + write a simple Python text assembler)
* Phase 2: Assembler and Cycle-Accurate Python Simulator
     * Define and implement the "assembly" syntax for segments
     * Implement assembler and simulator 
     * Implement test bench suitable for use in software and Verilog simulation.
     * Develop python peripheral models to tests OKPE against (uart, spi, and others)
* Phase 3: HDL Implementation 
     * Implement a hardware realization of the architecture
* Phase 4: Co-Simulation with Verilator / Icarus verilog / Cocotb
     * Port python simulator tests to Cocotb tests 
* Phase 5: Hardware realization via Tiny Tapeout flow (tt_tool.py --harden)
     * Local and github workflow clean hardening runs
* Phase 6: Tiny Tapeout FPGA realization
     * Develop the RP2 host driver code to download sequencer code and run OKPE
     * Generate real waveforms verified by a logic analyzer
     * Connect an MCU supporting various serial protocols to verify real world correctness
* Phase 7: Submit the design  

# Results

TBD
