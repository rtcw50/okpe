#!/usr/bin/env python3
"""
okpe_asm.py - Barebones 1-to-1 Assembler for the OKPE2 Segment Descriptor Engine.

Every statement maps 1-to-1 to a single 16-bit word in the output .hex file:
  - DC <uint16>
  - CONST_SEG CS=<0|1> CLK=<0|1> OE=<0|1> VAL=<0..15> TICKS=<1..128>
  - DATA_SEG  CS=<0|1> CLK=<0|1> MODE=<RX|TX|TXRX|JTAG> LANES=<1|2|4> RX_PIN=<0|1> TICKS=<1..128>
  - WAIT_SEG  CS=<0|1> CLK=<0|1> OE=<0|1> POL=<0|1> PIN=<0..7> TIMEOUT=<0..127>
  - DONE      [RST_TX] [RST_RX]
  - HALT      [RST_TX] [RST_RX]
  - JMP_AL    <target> [NOTIFY] [RST_TX] [RST_RX]
  - JMP_CNT   <count>, <target> [NOTIFY] [RST_TX] [RST_RX]
  - GPIO_WR   PIN=<0..7> VAL=<0|1> OE=<0|1> TICKS=<0..127>
"""

import argparse
import re
import sys
from typing import List, Tuple, Dict, Optional


class AsmError(Exception):
    """Exception raised for assembly syntax or range errors."""
    def __init__(self, line_num: int, message: str, source_line: str = ""):
        self.line_num = line_num
        self.message = message
        self.source_line = source_line.strip()
        super().__init__(f"Line {line_num}: {message}\n  > {self.source_line}")


class OKPE2Assembler:
    MAX_WORDS = 32  # Words 0x00..0x1F (4 Preamble words + 28 Segment Descriptors)

    def __init__(self):
        self.labels: Dict[str, int] = {}
        self.statements: List[Tuple[int, str, str]] = []  # (line_num, clean_stmt, orig_line)
        self.words: List[Tuple[int, str, str]] = []       # (word_val, comment, orig_line)

    # -------------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------------
    @staticmethod
    def parse_int(val_str: str, line_num: int, src: str,
                  min_val: Optional[int] = None, max_val: Optional[int] = None) -> int:
        try:
            val = int(val_str, 0)
        except ValueError:
            raise AsmError(line_num, f"Invalid integer '{val_str}'", src)
        if min_val is not None and val < min_val:
            raise AsmError(line_num, f"Value {val} is below minimum {min_val}", src)
        if max_val is not None and val > max_val:
            raise AsmError(line_num, f"Value {val} exceeds maximum {max_val}", src)
        return val

    @staticmethod
    def parse_bit(val_str: str, line_num: int, src: str) -> int:
        v = val_str.upper()
        if v in ("1", "ON"):
            return 1
        if v in ("0", "OFF"):
            return 0
        raise AsmError(line_num, f"Expected 0/1 or OFF/ON, got '{val_str}'", src)

    @staticmethod
    def parse_pin(val_str: str, line_num: int, src: str) -> int:
        v = val_str.upper()
        if v.startswith("GPIO"):
            v = v[4:]
        return OKPE2Assembler.parse_int(v, line_num, src, 0, 7)

    @staticmethod
    def parse_kv(tokens: List[str], required_keys: set, allowed_keys: set,
                 line_num: int, src: str) -> Dict[str, str]:
        kv = {}
        for tok in tokens:
            if "=" not in tok:
                raise AsmError(line_num, f"Expected KEY=VALUE argument, got '{tok}'", src)
            k, v = tok.split("=", 1)
            k = k.upper()
            if k not in allowed_keys:
                raise AsmError(line_num, f"Unknown parameter '{k}' (allowed: {sorted(allowed_keys)})", src)
            kv[k] = v.upper()

        missing = required_keys - set(kv.keys())
        if missing:
            raise AsmError(line_num, f"Missing required parameter(s): {sorted(missing)}", src)
        return kv

    # -------------------------------------------------------------------------
    # Pass 1: Strip comments & collect labels
    # -------------------------------------------------------------------------
    def pass1_collect_labels(self, source_text: str):
        self.labels.clear()
        self.statements.clear()
        pc = 0

        for line_num, raw_line in enumerate(source_text.splitlines(), start=1):
            line = re.split(r";|//|#", raw_line, maxsplit=1)[0].strip()
            if not line:
                continue

            # Extract leading label if present (e.g., "loop:")
            if ":" in line.split()[0]:
                label_tok = line.split()[0]
                if not label_tok.endswith(":"):
                    raise AsmError(line_num, f"Malformed label '{label_tok}'", raw_line)
                label_name = label_tok[:-1].upper()
                if not re.match(r"^[A-Z_][A-Z0-9_]*$", label_name):
                    raise AsmError(line_num, f"Invalid label identifier '{label_name}'", raw_line)
                if label_name in self.labels:
                    raise AsmError(line_num, f"Duplicate label '{label_name}'", raw_line)
                self.labels[label_name] = pc
                line = line[len(label_tok):].strip()

            if not line:
                continue

            if pc >= self.MAX_WORDS:
                raise AsmError(line_num, f"Program exceeds {self.MAX_WORDS} words (0x00..0x1F)", raw_line)

            self.statements.append((line_num, line, raw_line))
            pc += 1

    # -------------------------------------------------------------------------
    # Pass 2: Encode 16-bit words
    # -------------------------------------------------------------------------
    def encode_statement(self, line_num: int, stmt: str, orig_line: str) -> Tuple[int, str]:
        tokens = [t.strip() for t in re.split(r"[\s,]+", stmt) if t.strip()]
        mnemonic = tokens[0].upper()
        args = tokens[1:]

        # 1. DC <16-bit constant>
        if mnemonic == "DC":
            if len(args) != 1:
                raise AsmError(line_num, "DC requires a single 16-bit value", orig_line)
            val = self.parse_int(args[0], line_num, orig_line, 0, 0xFFFF)
            return val, f"DC 0x{val:04X}"

        # 2. CONST_SEG (SEG_TYPE = 00)
        if mnemonic == "CONST_SEG":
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
        if mnemonic == "DATA_SEG":
            req = {"CS", "CLK", "MODE", "LANES", "RX_PIN", "TICKS"}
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

            rx_pin = self.parse_int(kv["RX_PIN"], line_num, orig_line, 0, 1)
            ticks = self.parse_int(kv["TICKS"], line_num, orig_line, 1, 128)

            word = (
                (0b01 << 14)
                | (cs_val << 13)
                | (clk_en << 12)
                | (dir_mode << 10)
                | (lanes_enc << 8)
                | (rx_pin << 7)
                | (ticks - 1)
            )
            return word, f"DATA_SEG CS={cs_val} CLK={clk_en} MODE={kv['MODE']} LANES={lanes_val} RX_PIN={rx_pin} TICKS={ticks}"

        # 4. WAIT_SEG (SEG_TYPE = 10)
        if mnemonic == "WAIT_SEG":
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

        # 5. CTRL_SEG (SEG_TYPE = 11): DONE / HALT (CTRL_OP = 00)
        if mnemonic in ("DONE", "HALT"):
            notify = 1 if mnemonic == "DONE" else 0
            flags = {a.upper() for a in args}
            unknown = flags - {"RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in {mnemonic}: {sorted(unknown)}", orig_line)
            rst_tx = 1 if "RST_TX" in flags else 0
            rst_rx = 1 if "RST_RX" in flags else 0
            word = (0b11 << 14) | (0b00 << 12) | (notify << 11) | (rst_tx << 10) | (rst_rx << 9)
            return word, f"{mnemonic} RST_TX={rst_tx} RST_RX={rst_rx}"

        # 6. CTRL_SEG (SEG_TYPE = 11): JMP_AL (CTRL_OP = 01)
        if mnemonic == "JMP_AL":
            if not args:
                raise AsmError(line_num, "JMP_AL requires <target_addr_or_label>", orig_line)
            target_addr = self.resolve_target(args[0].upper(), line_num, orig_line)
            flags = {a.upper() for a in args[1:]}
            unknown = flags - {"NOTIFY", "RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in JMP_AL: {sorted(unknown)}", orig_line)
            notify = 1 if "NOTIFY" in flags else 0
            rst_tx = 1 if "RST_TX" in flags else 0
            rst_rx = 1 if "RST_RX" in flags else 0
            word = (
                (0b11 << 14)
                | (0b01 << 12)
                | (notify << 11)
                | (rst_tx << 10)
                | (rst_rx << 9)
                | (target_addr & 0x1F)
            )
            return word, f"JMP_AL TARGET=0x{target_addr:02X} NOTIFY={notify} RST_TX={rst_tx} RST_RX={rst_rx}"

        # 7. CTRL_SEG (SEG_TYPE = 11): JMP_CNT (CTRL_OP = 10)
        if mnemonic == "JMP_CNT":
            if len(args) < 2:
                raise AsmError(line_num, "JMP_CNT requires <count>, <target_addr_or_label>", orig_line)
            count = self.parse_int(args[0], line_num, orig_line, 1, 16)
            target_addr = self.resolve_target(args[1].upper(), line_num, orig_line)
            flags = {a.upper() for a in args[2:]}
            unknown = flags - {"NOTIFY", "RST_TX", "RST_RX"}
            if unknown:
                raise AsmError(line_num, f"Unknown flag(s) in JMP_CNT: {sorted(unknown)}", orig_line)
            notify = 1 if "NOTIFY" in flags else 0
            rst_tx = 1 if "RST_TX" in flags else 0
            rst_rx = 1 if "RST_RX" in flags else 0
            word = (
                (0b11 << 14)
                | (0b10 << 12)
                | (notify << 11)
                | (rst_tx << 10)
                | (rst_rx << 9)
                | ((count - 1) << 5)
                | (target_addr & 0x1F)
            )
            return word, f"JMP_CNT COUNT={count} TARGET=0x{target_addr:02X} NOTIFY={notify} RST_TX={rst_tx} RST_RX={rst_rx}"

        # 8. CTRL_SEG (SEG_TYPE = 11): GPIO_WR (CTRL_OP = 11)
        if mnemonic == "GPIO_WR":
            req = {"PIN", "VAL", "OE", "TICKS"}
            kv = self.parse_kv(args, req, req, line_num, orig_line)
            pin_idx = self.parse_pin(kv["PIN"], line_num, orig_line)
            pin_val = self.parse_bit(kv["VAL"], line_num, orig_line)
            oe = self.parse_bit(kv["OE"], line_num, orig_line)
            ticks = self.parse_int(kv["TICKS"], line_num, orig_line, 0, 127)
            word = (
                (0b11 << 14)
                | (0b11 << 12)
                | (oe << 11)
                | (pin_val << 10)
                | (pin_idx << 7)
                | ticks
            )
            return word, f"GPIO_WR PIN={pin_idx} VAL={pin_val} OE={oe} TICKS={ticks}"

        raise AsmError(line_num, f"Unknown instruction '{mnemonic}'", orig_line)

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
            self.words.append((word, comment, orig_line.strip()))
            binary_words.append(word)

        return binary_words

    def format_hex_output(self, include_comments: bool = True) -> str:
        lines = []
        for addr, (word, comment, _) in enumerate(self.words):
            if include_comments:
                lines.append(f"{word:04X} // [0x{addr:02X}] {comment}")
            else:
                lines.append(f"{word:04X}")
        return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="OKPE2 Barebones Segment Descriptor Assembler")
    parser.add_argument("input", help="Input .okpe assembly source file")
    parser.add_argument("-o", "--output", help="Output .hex file (default: stdout)")
    parser.add_argument("--no-comments", action="store_true", help="Emit pure hex words without // comments")
    args = parser.parse_args()

    try:
        with open(args.input, "r", encoding="utf-8") as f:
            src = f.read()
        asm = OKPE2Assembler()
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