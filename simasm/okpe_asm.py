#!/usr/bin/env python3
"""
okpe_asm.py - Assembler for the OKPE Segment Descriptor Engine.

Supports:
  - User-defined macros via:
      DEFINE <macro_name>
          <statements...>
      ENDDEF
  - Preamble directives: CFG_CLK, CFG_PINS, CFG_PINMUX, CFG_RESERVED, DC
  - Segment descriptors: CONST, DATA, WAIT
  - Control descriptors: DONE, GOTO, JMP_AL, LOOP, JMP_CNT, GPIO_WR
"""

import argparse
import re
import sys
from typing import List, Tuple, Dict, Union, Optional
from dataclasses import dataclass, field


class AsmError(Exception):
    """Exception raised for assembly syntax or range errors."""
    def __init__(self, line_num: int, message: str, source_line: str = ""):
        self.line_num = line_num
        self.message = message
        self.source_line = source_line.strip()
        super().__init__(f"Line {line_num}: {message}\n  > {self.source_line}")


@dataclass 
class MacroInfo:
    statements: List[Tuple[int, str, str]] = field(default_factory=list)
    count: int = 0

class OKPEAssembler:
    MAX_WORDS = 32  # Words 0x00..0x1F (4 Preamble words + 28 Segment Descriptors)

    RESERVED_KEYWORDS = {
        "DEFINE", "ENDDEF", "EQU",
        "DC", "CFG_CLK", "CFG_PINS", "CFG_PINMUX", "CFG_RESERVED",
        "CONST","CONST_SEG", "DATA","DATA_SEG" "WAIT","WAIT_SEG",
        "DONE", "GOTO", "JMP_AL", "LOOP", "JMP_CNT", "GPIO_WR",
    }
    RESERVED_SETTING_WORDS = {
        "IN", "OUT", "HIZ", "IO", "PP", "OD", "RSVD", "INT", "FRAC",
        "P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8",
        "RX", "TX", "TXRX", "JTAG", 
        "CLK", "CS", "MODE", "LANES", "PIN_SEL", "TICKS",
        "TIMEOUT", "OE", "POL", "PIN", "NOTIFY", "RST_RX", "RST_TX"
        "ON", "OFF", "HIGH", "LOW", "LSB", "MSB",
        "TRUE", "FALSE", 
        "GPIO0", "GPIO1","GPIO2", "GPIO3","GPIO4", "GPIO5","GPIO6", "GPIO7"
    }

    def __init__(self, show=False):
        # macro_name -> List [List of (line_num, statement, original_line , expansion count]
#        self.macros: Dict[str, Tuple[List[Tuple[int, str, str]], int ]]  = {}
        self.macros: Dict[str, MacroInfo] = {}
        self.labels: Dict[str, int] = {}
        self.equs: Dict[str, int | str | None] = {}
        self.statements: List[Tuple[int, str, str]] = []  # (line_num, clean_stmt, orig_line)
        self.words: List[Tuple[int, str, str]] = []       # (word_val, comment, orig_line)
        self.cfg_pins_val: Optional[int] = None  # Store the CFG_PINS value for reference
        self.pinmux_cs: Optional[int] = None  # Store the CFG_PINMUX CS pin for reference
        self.pinmux_sclk: Optional[int] = None  # Store the CFG_PINMUX SCLK pin for reference
        self.show = show # Show assembled code immediately

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------
    def parse_int(self, val_str: str, line_num: int, src: str,
                  min_val: Optional[int] = None, max_val: Optional[int] = None) -> int:

        val_str = val_str.upper()

        # Look up symbol
        if val_str in self.equs:
            val_str = self.equs[val_str]

        try:
            val = int(val_str, 0)
        except ValueError:
            raise AsmError(line_num, f"Invalid integer '{val_str}' (undefined ?)", src)
        if min_val is not None and val < min_val:
            raise AsmError(line_num, f"Value {val} is below minimum {min_val}", src)
        if max_val is not None and val > max_val:
            raise AsmError(line_num, f"Value {val} exceeds maximum {max_val}", src)
        return val

    def parse_bit(self, val_str: str, line_num: int, src: str) -> int:
        v = val_str.upper()
        # Look up symbol
        if v in self.equs:
            v = self.equs[v]

        if v==1 or v in ("1", "ON", "HIGH", "TRUE"):
            return 1
        if v==0 or v in ("0", "OFF", "LOW", "FALSE"):
            return 0
        raise AsmError(line_num, f"Expected 0/1,OFF/ON,LOW/HIGH,FALSE/TRUE  got '{val_str}'", src)


    def parse_dir(self, val_str: str, line_num: int, src: str) -> int:
        v = val_str.upper()
        # Look up symbol
        if v in self.equs:
            v = self.equs[v]

        if v==1 or v in ("1", "MSB"):
            return 1
        if v==0 or v in ("0", "LSB"):
            return 0
        raise AsmError(line_num, f"Invalid boolean/bit flag '{val_str}'", src)

    def parse_pin(self, val_str: str, line_num: int, src: str) -> int:
        v = val_str.upper()
        # Look up symbol
        if v in self.equs:
            v = self.equs[v]

        if v.startswith("GPIO"):
            v = v[4:]
        return self.parse_int(v, line_num, src, 0, 7)

    def parse_kv_args(self, tokens: List[str], line_num: int, src: str) -> Dict[str, str]:
        """Parses KEY=VALUE tokens into a dictionary for preamble helpers."""
        kv = {}
        for tok in tokens:
            if "=" not in tok:
                raise AsmError(line_num, f"Expected KEY=VALUE argument, got '{tok}'", src)
            k, v = tok.split("=", 1)
            v = v.upper()
            # Look up symbol
            if v in self.equs:
                v = self.equs[v]

            kv[k.upper()] = v
        return kv

    def parse_kv(self, tokens: List[str], required_keys: set, allowed_keys: set,
                 line_num: int, src: str) -> Dict[str, str]:
        kv = {}
        for tok in tokens:
            if "=" not in tok:
                raise AsmError(line_num, f"Expected KEY=VALUE argument, got '{tok}'", src)
            k, v = tok.split("=", 1)
            k = k.upper()
            if k not in allowed_keys:
                raise AsmError(line_num, f"Unknown parameter '{k}' (allowed: {sorted(allowed_keys)})", src)
            v = v.upper()
            # Look up symbol
            if v in self.equs:
                v = self.equs[v]
            kv[k] = v

        missing = required_keys - set(kv.keys())
        if missing:
            raise AsmError(line_num, f"Missing required parameter(s): {sorted(missing)}", src)
        return kv

    # -------------------------------------------------------------------------
    # Pass 1: Parse DEFINE..ENDDEF macros, expand macros, and collect labels and equs
    # -------------------------------------------------------------------------
    def _expand_statement_or_macro(self, line_num: int, stmt: str, orig_line: str) -> List[Tuple[int, str, str]]:
        """Recursively expands a statement if its first token is a defined macro."""

        tokens = [t.strip() for t in re.split(r"[\s,]+", stmt) if t.strip()]
        mnemonic = tokens[0].upper()

        if mnemonic in self.macros:
            if len(tokens) > 1:
                raise AsmError(line_num, f"Macro '{mnemonic}' does not take arguments", orig_line)
            statements = self.macros[mnemonic].statements
            # Each macro expansion increases the expansion count
            expansion_count = self.macros[mnemonic].count + 1
            # Next expansion will use this expansion value
            self.macros[mnemonic].count = expansion_count

            expanded = []
            for m_line_num, m_stmt, m_orig in statements:
                m_new_stmt = m_stmt
                # Tokenize the macro statement to check for labels that need to be uniquified
                m_tokens = [t.strip() for t in re.split(r"[\s,]+", m_stmt) if t.strip()]
                macro_invocation = m_tokens[0]
                # Macro cannot expand itself recursively 
                if macro_invocation == mnemonic: 
                    raise AsmError(line_num, f"Recursive macro invocation detected for '{mnemonic}'", orig_line)
                # Can expand other macros within a macro, however.
                if macro_invocation in self.macros:
                    expanded.extend(self._expand_statement_or_macro(m_line_num, m_stmt, m_orig))
                    continue

                if m_tokens[0] in ["GOTO", "JMP_AL", "LOOP", "JMP_CNT"]:
                    # For control flow instructions, we need to ensure that any labels used as targets are also uniquified
                    token_index = 2 if m_tokens[0] in ["LOOP", "JMP_CNT"] else 1
                    target_token = m_tokens[token_index] if len(m_tokens) > 1 else None
                    unique_target = f"{target_token}_{expansion_count}"
                    m_new_stmt = m_stmt.replace(target_token, unique_target.upper(), 1)
                    #line_info[line_info.index((m_line_num, m_stmt, m_orig))] = ( m_line_num, m_new_stmt, m_orig)
                if m_tokens and ":" in m_tokens[0]:
                    label_tok = m_tokens[0]
                    if not label_tok.startswith("@"):
                        raise AsmError(m_line_num, "Macro labels must start with '@' to avoid collisions", m_orig)
                    # Generate a unique label by appending a counter
                    unique_label = f"{label_tok[:-1]}_{expansion_count}:".upper()
                    m_new_stmt = m_stmt.replace(label_tok, unique_label, 1)
                    #line_info[line_info.index((m_line_num, m_stmt, m_orig))] = ( m_line_num, m_new_stmt, m_orig)
                expanded.append((m_line_num, m_new_stmt, m_orig))
            return expanded

        return [(line_num, stmt, orig_line)]

    def handle_equ(self, line_num: int, stmt: str, raw_line: str) -> Tuple[bool, str | None, int | str | None]:
        line = re.split(r";|//|#", stmt, maxsplit=1)[0].strip()
        if not line:
            return False

        tokens = [t.strip() for t in re.split(r"[\s,]+", stmt) if t.strip()]

        if len(tokens) == 3: # check for EQU
            equ_kw = tokens[1].upper()
            if equ_kw == "EQU":
                return (True, tokens[0].upper(), tokens[2])
        return (False, None, None)

    def handle_label(self, line_num: int, line: str, raw_line: str, pc: int):
        if ":" in line.split()[0]:
            label_tok = line.split()[0]
            if not label_tok.endswith(":"):
                raise AsmError(line_num, f"Malformed label '{label_tok}'", raw_line)
            label_name = label_tok[:-1].upper()
            if not re.match(r"^[@]*[A-Z_][A-Z0-9_]*$", label_name):
                raise AsmError(line_num, f"Invalid label identifier '{label_name}'", raw_line)
            if label_name in self.labels:
                raise AsmError(line_num, f"Duplicate label '{label_name}'", raw_line)
            self.labels[label_name] = pc
            if self.show:
                print (f"{label_name}") 
            line = line[len(label_tok):].strip()
        return line

    def pass1_collect_labels(self, source_text: str):
        self.macros.clear()
        self.labels.clear()
        self.equs.clear()
        self.statements.clear()
        pc = 0

        in_macro: Optional[str] = None
        macro_start_line = 0

        for line_num, raw_line in enumerate(source_text.splitlines(), start=1):
            line = re.split(r";|//|#", raw_line, maxsplit=1)[0].strip()
            if not line:
                continue

            tokens = [t.strip() for t in re.split(r"[\s,]+", line) if t.strip()]
            first_upper = tokens[0].upper()

            # Handle DEFINE <macro_name>
            if first_upper == "DEFINE":
                if in_macro is not None:
                    raise AsmError(line_num, f"Cannot nest DEFINE inside macro '{in_macro}'", raw_line)
                if len(tokens) != 2:
                    raise AsmError(line_num, "DEFINE requires a single macro name: DEFINE <name>", raw_line)
                macro_name = tokens[1].upper()
                if not re.match(r"^[A-Z_][A-Z0-9_]*$", macro_name):
                    raise AsmError(line_num, f"Invalid macro identifier '{macro_name}'", raw_line)
                if macro_name in self.RESERVED_KEYWORDS:
                    raise AsmError(line_num, f"Cannot use reserved keyword '{macro_name}' as macro name", raw_line)
                if macro_name in self.macros:
                    raise AsmError(line_num, f"Duplicate macro definition '{macro_name}'", raw_line)
                in_macro = macro_name
                macro_start_line = line_num
                macro_body = MacroInfo() 
                continue

            # Handle ENDDEF
            if first_upper == "ENDDEF":
                if in_macro is None:
                    raise AsmError(line_num, "ENDDEF without matching DEFINE", raw_line)
                if len(tokens) != 1:
                    raise AsmError(line_num, "ENDDEF takes no arguments", raw_line)
                self.macros[in_macro] = macro_body
                in_macro = None
                continue

            # If currently recording inside a DEFINE ... ENDDEF block
            if in_macro is not None:
                macro_body.statements.append((line_num, line, raw_line))
                continue

            # Label
            line = self.handle_label(line_num, line, raw_line, pc)
            if not line:
                continue

            # EQU
            (is_equ_stmt, sym, val) = self.handle_equ(line_num, line, raw_line)
            if is_equ_stmt:
                if sym in self.RESERVED_SETTING_WORDS:
                    raise AsmError(line_num, f"{sym} is a reserved word", raw_line)
                if sym in self.equs:
                    raise AsmError(line_num, f"{sym} EQU already defined: {sym} EQU {self.equs[sym]}", raw_line)
                self.equs[sym] = val 


            # Expand statement (if it is a macro invocation, substitute its statements verbatim)
            expanded_stmts = self._expand_statement_or_macro(line_num, line, raw_line)
            for exp_line_num, exp_stmt, exp_orig in expanded_stmts:
                # Handle macro labels
                exp_stmt = self.handle_label(exp_line_num, exp_stmt, exp_orig, pc)
                # label should be gone now (its in the label symbol table)
                if not exp_stmt:
                    continue
                if pc >= self.MAX_WORDS:
                    raise AsmError(exp_line_num, f"Program exceeds {self.MAX_WORDS} words (0x00..0x1F)", exp_orig)
                if is_equ_stmt:
                    if self.show:
                        print (f"{exp_line_num:#4d}:       {exp_stmt}")
                    # Do not advance pc, do not add to statements to encode
                    continue

                if self.show:
                    print (f"{exp_line_num:#4d}:{pc:#04x} {exp_stmt}")
                    
                self.statements.append((exp_line_num, exp_stmt, exp_orig))
                pc += 1

        if in_macro is not None:
            raise AsmError(macro_start_line, f"Unclosed DEFINE '{in_macro}' (missing ENDDEF)", "")

    def get_cfg_pins_listing(self, word: int) -> str:
        pinmode_str = "CFG_PINS "
        pinmode_map = {0b00: "IN", 0b01 : "OUT", 0b01: "IO", 0b10: "OD", 0b11: "RSVD"}
        for i in range(8):
            val = word & 0b11
            pinmode = f"P{i}={pinmode_map[val]}"
            pinmode_str += pinmode + " "
            word = word >> 2
        return pinmode_str


    # -------------------------------------------------------------------------
    # Pass 2: Encode 16-bit words
    # -------------------------------------------------------------------------
    def encode_statement(self, line_num: int, stmt: str, orig_line: str) -> Tuple[int | None, str]:
        tokens = [t.strip() for t in re.split(r"[\s,]+", stmt) if t.strip()]
        mnemonic = tokens[0].upper()
        args = tokens[1:]

        # For EQU, nothing is emitted
        if len(tokens) == 3:
            if tokens[1].upper() == "EQU":
                sym = tokens[0] 
                return None,f"{sym} EQU {self.equs[sym]}"
            

        # DC <16-bit constant>
        if mnemonic == "DC":
            if len(args) != 1:
                raise AsmError(line_num, "DC requires a single 16-bit value", orig_line)
            val = self.parse_int(args[0], line_num, orig_line, 0, 0xFFFF)
            return val, f"DC 0x{val:04X}"

        # Friendly Preamble Helpers (Words 0x00..0x03)
        if mnemonic == "CFG_CLK":
            kv = self.parse_kv_args(args, line_num, orig_line)
            int_div = self.parse_int(kv.get("INT", "2"), line_num, orig_line, 2, 255)
            frac_div = self.parse_int(kv.get("FRAC", "0"), line_num, orig_line, 0, 255)
            word = (int_div << 8) | frac_div
            return word, f"CFG_CLK INT={int_div} FRAC={frac_div}"

        if mnemonic == "CFG_PINS":
            # Either CFG_PINS <16-bit hex> or CFG_PINS P0=OUT P1=IN P2=OD ...
            if len(args) == 1 and "=" not in args[0]:
                word = self.parse_int(args[0], line_num, orig_line, 0, 0xFFFF)
                return word, f"CFG_PINS 0x{word:04X}"
            kv = self.parse_kv_args(args, line_num, orig_line)
            word = 0
            mode_map = {"IN": 0b00, "HIZ": 0b00, "OUT": 0b01, "IO": 0b01, "PP": 0b01, "OD": 0b10, "RSVD": 0b11}
            default_mode = mode_map.get(kv.get("DEFAULT", "IN"), 0b00)
            for pin in range(8):
                key = f"P{pin}" if f"P{pin}" in kv else f"GPIO{pin}"
                m_str = kv.get(key, None)
                if m_str is not None:
                    if m_str not in mode_map:
                        raise AsmError(line_num, f"Invalid pin mode '{m_str}' (use IN, OUT, OD)", orig_line)
                    m_val = mode_map[m_str]
                else:
                    m_val = default_mode
                word |= (m_val << (pin * 2))
                self.cfg_pins_val = word  # Store the CFG_PINS value for reference
            cfg_pins_listing = self.get_cfg_pins_listing(word)
            return word, cfg_pins_listing 
            #return word, f"CFG_PINS 0x{word:04X}"

        if mnemonic == "CFG_PINMUX":
            kv = self.parse_kv_args(args, line_num, orig_line)
            cs_n = self.parse_pin(kv.get("CS", kv.get("CS_N", "1")), line_num, orig_line)
            sclk = self.parse_pin(kv.get("SCLK", kv.get("SCK", "0")), line_num, orig_line)
            data0 = self.parse_pin(kv.get("DATA0", "2"), line_num, orig_line)
            cpol = self.parse_bit(kv.get("CPOL", "0"), line_num, orig_line)
            cpha = self.parse_bit(kv.get("CPHA", "0"), line_num, orig_line)
            dir_bit = self.parse_dir(kv.get("DIR", "MSB"), line_num, orig_line)
            if cs_n == sclk:
                raise AsmError(line_num, f"CFG_PINMUX conflict: CS_N and SCLK both mapped to GPIO{cs_n}", orig_line)
            word = ((cs_n & 0x7) << 10) | ((sclk & 0x7) << 7) | (cpol << 5) | (cpha << 4) | ((data0 & 0x7) << 1) | dir_bit
            self.pinmux_cs = cs_n  # Store the CFG_PINMUX CS pin for reference
            self.pinmux_sclk = sclk  # Store the CFG_PINMUX SCLK pin for reference
            return word, f"CFG_PINMUX CS=GPIO{cs_n} SCLK=GPIO{sclk} DATA0=GPIO{data0} CPOL={cpol} CPHA={cpha} DIR={'MSB' if dir_bit else 'LSB'}"

        if mnemonic == "CFG_RESERVED":
            val = self.parse_int(args[0], line_num, orig_line, 0, 0xFFFF) if args else 0
            return val, f"CFG_RESERVED 0x{val:04X}"

        # 2. CONST_SEG (SEG_TYPE = 00)
        if mnemonic in ("CONST", "CONST_SEG"):
            keys = {"CS", "CLK", "OE", "VAL", "TICKS"}
            kv = self.parse_kv(args, keys, keys, line_num, orig_line)
            cs_val = self.parse_bit(kv["CS"], line_num, orig_line)
            clk_en = self.parse_bit(kv["CLK"], line_num, orig_line)
            oe = self.parse_bit(kv["OE"], line_num, orig_line)
            pin_val = self.parse_int(kv["VAL"], line_num, orig_line, 0, 15)
            ticks = self.parse_int(kv["TICKS"], line_num, orig_line, 1, 128)
            word = (
                (0b00 << 14)
                | (cs_val << 13)
                | (clk_en << 12)
                | (oe << 11)
                | (pin_val << 7)
                | (ticks - 1)
            )
            return word, f"CONST_SEG CS={cs_val} CLK={clk_en} OE={oe} VAL=0x{pin_val:X} TICKS={ticks}"

        # 3. DATA_SEG (SEG_TYPE = 01)
        if mnemonic in ("DATA", "DATA_SEG"):
            req = {"CS", "CLK", "MODE", "LANES", "PIN_SEL", "TICKS"}
            kv = self.parse_kv(args, req, req, line_num, orig_line)
            cs_val = self.parse_bit(kv["CS"], line_num, orig_line)
            clk_en = self.parse_bit(kv["CLK"], line_num, orig_line)

            mode_map = {"RX": 0b00, "TX": 0b01, "TXRX": 0b10, "JTAG": 0b11}
            if kv["MODE"] not in mode_map:
                raise AsmError(line_num, f"Invalid MODE '{kv['MODE']}' (use RX, TX, TXRX, JTAG)", orig_line)
            dir_mode = mode_map[kv["MODE"]]

            lanes_val = self.parse_int(kv["LANES"], line_num, orig_line)
            lanes_map = {1: 0b00, 2: 0b01, 4: 0b10}
            if lanes_val not in lanes_map:
                raise AsmError(line_num, f"Invalid LANES '{lanes_val}' (must be 1, 2, or 4)", orig_line)
            lanes_enc = lanes_map[lanes_val]

            pin_sel = self.parse_int(kv["PIN_SEL"], line_num, orig_line, 0, 1)
            ticks = self.parse_int(kv["TICKS"], line_num, orig_line, 1, 128)

            word = (
                (0b01 << 14)
                | (cs_val << 13)
                | (clk_en << 12)
                | (dir_mode << 10)
                | (lanes_enc << 8)
                | (pin_sel << 7)
                | (ticks - 1)
            )
            return word, f"DATA_SEG CS={cs_val} CLK={clk_en} MODE={kv['MODE']} LANES={lanes_val} PIN_SEL={pin_sel} TICKS={ticks}"

        # 4. WAIT_SEG (SEG_TYPE = 10)
        if mnemonic in ("WAIT", "WAIT_SEG"):
            req = {"CS", "CLK", "OE", "POL", "PIN", "TIMEOUT"}
            kv = self.parse_kv(args, req, req, line_num, orig_line)
            cs_val = self.parse_bit(kv["CS"], line_num, orig_line)
            clk_en = self.parse_bit(kv["CLK"], line_num, orig_line)
            oe = self.parse_bit(kv["OE"], line_num, orig_line)
            pol = self.parse_bit(kv["POL"], line_num, orig_line)
            pin_idx = self.parse_pin(kv["PIN"], line_num, orig_line)
            timeout = self.parse_int(kv["TIMEOUT"], line_num, orig_line, 0, 127)

            word = (
                (0b10 << 14)
                | (cs_val << 13)
                | (clk_en << 12)
                | (oe << 11)
                | (pol << 10)
                | (pin_idx << 7)
                | timeout
            )
            return word, f"WAIT_SEG CS={cs_val} CLK={clk_en} OE={oe} POL={pol} PIN={pin_idx} TIMEOUT={timeout}"

        # 5. CTRL_SEG (SEG_TYPE = 11): DONE  (CTRL_OP = 00)
        if mnemonic == "DONE":
            echo_flags = ""
            flags = {a.upper() for a in args}
            unknown = flags - {"NOTIFY", "RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in {mnemonic}: {sorted(unknown)}", orig_line)
            notify = 1 if "NOTIFY" in flags else 0  
            echo_flags += "NOTIFY" if notify == 1 else ""
            rst_tx = 1 if "RST_TX" in flags else 0
            echo_flags += " RST_TX" if rst_tx == 1 else ""
            rst_rx = 1 if "RST_RX" in flags else 0
            echo_flags += " RST_RX" if rst_rx == 1 else ""
            word = (0b11 << 14) | (0b00 << 12) | (notify << 11) | (rst_tx << 10) | (rst_rx << 9)
            return word, f"DONE {echo_flags}"

        # 6. CTRL_SEG (SEG_TYPE = 11): JMP_AL (CTRL_OP = 01)
        if mnemonic == "GOTO" or mnemonic == "JMP_AL":
            echo_flags = ""
            if not args:
                raise AsmError(line_num, f"{mnemonic} requires <target_addr_or_label>", orig_line)
            target_addr = self.resolve_target(args[0].upper(), line_num, orig_line)
            flags = {a.upper() for a in args[1:]}
            unknown = flags - {"NOTIFY", "RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in {mnemonic}: {sorted(unknown)}", orig_line)
            notify = 1 if "NOTIFY" in flags else 0
            echo_flags += "NOTIFY" if notify == 1 else ""
            rst_tx = 1 if "RST_TX" in flags else 0
            echo_flags += " RST_TX" if rst_tx == 1 else ""
            rst_rx = 1 if "RST_RX" in flags else 0
            echo_flags += " RST_RX" if rst_rx == 1 else ""
            word = (
                (0b11 << 14)
                | (0b01 << 12)
                | (notify << 11)
                | (rst_tx << 10)
                | (rst_rx << 9)
                | (target_addr & 0x1F)
            )
            return word, f"{mnemonic} TARGET=0x{target_addr:02X} {echo_flags}"

        # 7. CTRL_SEG (SEG_TYPE = 11): JMP_CNT (CTRL_OP = 10)
        if mnemonic == "LOOP" or mnemonic == "JMP_CNT":
            echo_flags = ""
            if len(args) < 2:
                raise AsmError(line_num, f"{mnemonic} requires <count>, <target_addr_or_label>", orig_line)
            count = self.parse_int(args[0], line_num, orig_line, 1, 16)
            target_addr = self.resolve_target(args[1].upper(), line_num, orig_line)
            flags = {a.upper() for a in args[2:]}
            unknown = flags - {"NOTIFY", "RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in {mnemonic}: {sorted(unknown)}", orig_line)
            notify = 1 if "NOTIFY" in flags else 0
            echo_flags += "NOTIFY" if notify == 1 else ""
            rst_tx = 1 if "RST_TX" in flags else 0
            echo_flags += " RST_TX" if rst_tx == 1 else ""
            rst_rx = 1 if "RST_RX" in flags else 0
            echo_flags += " RST_RX" if rst_rx == 1 else ""
            word = (
                (0b11 << 14)
                | (0b10 << 12)
                | (notify << 11)
                | (rst_tx << 10)
                | (rst_rx << 9)
                | ((count - 1) << 5)
                | (target_addr & 0x1F)
            )
            return word, f"{mnemonic} COUNT={count} TARGET=0x{target_addr:02X} {echo_flags}"

        # 8. CTRL_SEG (SEG_TYPE = 11): GPIO_WR (CTRL_OP = 11)
        if mnemonic == "GPIO_WR":
            req = {"PIN", "VAL", "OE", "TICKS"}
            kv = self.parse_kv(args, req, req, line_num, orig_line)
            pin_idx = self.parse_pin(kv["PIN"], line_num, orig_line)
            pin_val = self.parse_bit(kv["VAL"], line_num, orig_line)
            oe = self.parse_bit(kv["OE"], line_num, orig_line)
            ticks = self.parse_int(kv["TICKS"], line_num, orig_line, 0, 127)
            if self.pinmux_sclk is not None and pin_idx == self.pinmux_sclk:
                print(f"[Assembler Warning] Line {line_num}: GPIO_WR targets GPIO{pin_idx}, which is overridden by SCLK in CFG_PINMUX", file=sys.stderr)
            if self.pinmux_cs is not None and pin_idx == self.pinmux_cs:
                print(f"[Assembler Warning] Line {line_num}: GPIO_WR targets GPIO{pin_idx}, which is overridden by CS_N in CFG_PINMUX", file=sys.stderr)
            if oe == 1 and self.cfg_pins_val is not None:
                pad_mode = (self.cfg_pins_val >> (pin_idx * 2)) & 0b11
                if pad_mode == 0b00:
                    print(f"[Assembler Warning] Line {line_num}: GPIO_WR sets OE=1 on GPIO{pin_idx}, but CFG_PINS has GPIO{pin_idx} set to IN (Hi-Z)", file=sys.stderr)           
            word = (
                (0b11 << 14)
                | (0b11 << 12)
                | (oe << 11)
                | (pin_val << 10)
                | (pin_idx << 7)
                | ticks
            )
            return word, f"GPIO_WR PIN={pin_idx} VAL={pin_val} OE={oe} TICKS={ticks}"

        raise AsmError(line_num, f"Unknown instruction or macro '{mnemonic}'", orig_line)

    def resolve_target(self, token: str, line_num: int, orig_line: str) -> int:
        if token in self.labels:
            return self.labels[token]
        return self.parse_int(token, line_num, orig_line, 0, self.MAX_WORDS - 1)

    def assemble(self, source_text: str) -> List[int]:
        self.pass1_collect_labels(source_text)
        self.words.clear()
        binary_words = []

        for line_num, stmt, orig_line in self.statements:
            word, comment = self.encode_statement(line_num, stmt, orig_line)
            if word is not None:
                self.words.append((word, comment, orig_line.strip()))
                binary_words.append(word)

        return binary_words

    def reset(self):
        self.macros.clear()
        self.labels.clear()
        self.statements.clear()
        self.words.clear()

    def format_hex_output(self, include_comments: bool = True) -> str:
        lines = []
        for addr, (word, comment, _) in enumerate(self.words):
            if include_comments:
                matching_labels = [label for label, label_addr in self.labels.items() if label_addr == addr]
                if matching_labels:
                    label_comment = " ".join(f"{label}:" for label in matching_labels)
                    lines.append(f"// {label_comment}")
                lines.append(f"{word:04X} // [0x{addr:02X}] {comment}")
            else:
                lines.append(f"{word:04X}")
        return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="OKPE Segment Descriptor Assembler")
    parser.add_argument("input", help="Input .okpe assembly source file")
    parser.add_argument("-o", "--output", help="Output to OUTPUT file (default: stdout)")
    parser.add_argument("--no-comments", action="store_true", help="Emit pure hex words without // comments")
    args = parser.parse_args()

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            src = f.read()
        asm = OKPEAssembler()
        asm.assemble(src)
        hex_out = asm.format_hex_output(include_comments=not args.no_comments)

        if args.output:
            with open(args.output, "w", encoding="utf-8") as out_f:
                out_f.write(hex_out)
            print(f"Assembled {len(asm.words)} words -> {args.output}")
        else:
            sys.stdout.write(hex_out)

    except AsmError as e:
        print(f"[Assembler Error] {e}", file=sys.stderr)
        sys.exit(1)
    except OSError as e:
        print(f"[File Error] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()