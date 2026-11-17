# okpe2
OK Protocol Engine, version 2

# Introduction

okpe2 is an experimental hardware design of a generic serial protocol engine. 
That is, we're designing an ASIC or a module that can be an SPI, I2C, CAN, or 
other serial peripheral by means of a programmable device. Initially, we're 
targeting a device with 8 GPIO pins. The engine will consist of one independent 
generator, but architected such that additional GPIO pins and protocol engines 
could be added in the future. 

This is version 2 of okpe, okpe2. The first design, okpe, borrowed too heavily 
from prior art defined by Raspberry PI PIO design. Working with Gemini 3.8 Flash
LLM, we found it basically duplicated many of PIO's patent protected ideas.
So okpe2 is a new design, suitable of open-source availability.

The plan is to represent protocols as a series of segment descriptor. Each
descriptor will represent some portion of the protocol signalling requirements.

A goal is to be small: 1K to 2K gates, excluding memory. 

Mostly this is an exercise in going from idea to a GDS chip database and learning 
a lot about the system and chip design process. 

We plan to rely heavily on LLMs for ideas, reviews, and coding. All of the LLMs
ideas will be reviewed. 

# Road Map and Methodology

Here's the process flow we'll follow:

  Phase 1: Architecture Definition 
     * Write architecture document
     * Define segment semantics and system operation
  (Define 16-bit encoding + write a simple Python text assembler)
                 │
                 ▼
  Phase 2: Assembler and Cycle-Accurate Python Simulator
     * Define and implement the "assembly" syntax for segments
     * Implement assembler and simulator 
     * Implement test bench suitable for use in software and Verilog simulation.
                 │
                 ▼
  Phase 3: HDL Implementation (SpinalHDL / Chisel / Veryl)
     * Implement a hardware realization of the architecture
                 │
                 ▼
  Phase 4: Co-Simulation with Verilator / Cocotb
     * Compare HDL against the  Golden Model cycle-by-cycle)

# Installation and Prerequisites

* python3
* pytest
* pytest-asyncio
* python3-typing-extensions
* python3-pip

# Assembler and Simulator

TBD.

# Hardware Implementation

TBD.

