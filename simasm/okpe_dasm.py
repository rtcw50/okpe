#!/usr/bin/env python3
"""
okpe_dasm.py - Standalone Disassembler for OKPE / OKPE2.

Decodes 16-bit OKPE configuration preamble words (0x00..0x03) and executable
segment descriptors (0x04..0x1F) into legal OKPE assembly syntax.
"""

import sys
from typing import List, Optional, Set, Tuple


class OKPEDisassembler:
    MAX_MEMORY_WORDS = 32  # Addresses 0x00 .. 0x1F

    PIN_MODE_MAP = {
        0b00: "IN",
        0b01: "OUT",
        0b10: "OD",
    }

    DIR_MODE_MAP = {
        0b00: "RX",
        0b01: "TX",
        0b10: "TXRX",
        0b11: "JTAG",
    }

    LANES_MAP = {
        0b00: 1,
        0b01: 2,
        0b10: 4,
    }

    def __init__(self, print_addr: bool = False):
        self.print_addr = print_addr
        self.output_file = None

    def _decode_cfg_clk(self, word: int) -> Optional[str]:
        int_div = (word >> 8) & 0xFF
        frac_div = word & 0xFF
        if int_div < 2:
            return None
        return f"CFG_CLK INT={int_div} FRAC={frac_div}"

    def _decode_cfg_pins(self, word: int) -> Optional[str]:
        parts = []
        for p in range(8):
            mode_bits = (word >> (p * 2)) & 0b11
            if mode_bits not in self.PIN_MODE_MAP:
                return None
            parts.append(f"P{p}={self.PIN_MODE_MAP[mode_bits]}")
        return "CFG_PINS " + " ".join(parts)

    def _decode_cfg_pinmux(self, word: int) -> Optional[str]:
        # Check reserved bits [15:13] and [6]
        if (word & 0xE040) != 0:
            return None
        cs_pin = (word >> 10) & 0x7
        sclk_pin = (word >> 7) & 0x7
        cpol = (word >> 5) & 0x1
        cpha = (word >> 4) & 0x1
        data0_pin = (word >> 1) & 0x7
        dir_bit = word & 0x1
        dir_str = "MSB" if dir_bit == 1 else "LSB"
        return (
            f"CFG_PINMUX SCLK=GPIO{sclk_pin} CS=GPIO{cs_pin} "
            f"DATA0=GPIO{data0_pin} CPOL={cpol} CPHA={cpha} DIR={dir_str}"
        )

    def _decode_cfg_reserved(self, word: int) -> Optional[str]:
        return f"CFG_RESERVED 0x{word:04X}"

    def _decode_const_seg(self, word: int) -> Optional[str]:
        cs_val = (word >> 13) & 0x1
        clk_en = (word >> 12) & 0x1
        oe = (word >> 11) & 0x1
        pin_val = (word >> 7) & 0xF
        ticks = (word & 0x7F) + 1
        return f"CONST_SEG CS={cs_val} CLK={clk_en} OE={oe} VAL=0x{pin_val:X} TICKS={ticks}"

    def _decode_data_seg(self, word: int) -> Optional[str]:
        cs_val = (word >> 13) & 0x1
        clk_en = (word >> 12) & 0x1
        dir_bits = (word >> 10) & 0b11
        lanes_bits = (word >> 8) & 0b11
        pin_sel = (word >> 7) & 0x1
        ticks = (word & 0x7F) + 1

        if lanes_bits not in self.LANES_MAP:
            return None
        mode_str = self.DIR_MODE_MAP[dir_bits]
        lanes_val = self.LANES_MAP[lanes_bits]
        return (
            f"DATA_SEG CS={cs_val} CLK={clk_en} MODE={mode_str} "
            f"LANES={lanes_val} PIN_SEL={pin_sel} TICKS={ticks}"
        )

    def _decode_wait_seg(self, word: int) -> Optional[str]:
        cs_val = (word >> 13) & 0x1
        clk_en = (word >> 12) & 0x1
        oe = (word >> 11) & 0x1
        pol = (word >> 10) & 0x1
        pin_idx = (word >> 7) & 0x7
        timeout = word & 0x7F
        return (
            f"WAIT_SEG CS={cs_val} CLK={clk_en} OE={oe} "
            f"PIN=GPIO{pin_idx} POL={pol} TIMEOUT={timeout}"
        )

    def _decode_ctrl_seg(
        self, word: int, valid_label_addrs: Set[int]
    ) -> Optional[str]:
        ctrl_op = (word >> 12) & 0b11

        if ctrl_op == 0b11:  # GPIO_WR
            oe = (word >> 11) & 0x1
            pin_val = (word >> 10) & 0x1
            pin_idx = (word >> 7) & 0x7
            ticks = word & 0x7F
            return f"GPIO_WR PIN=GPIO{pin_idx} OE={oe} VAL={pin_val} TICKS={ticks}"

        notify = (word >> 11) & 0x1
        rst_tx = (word >> 10) & 0x1
        rst_rx = (word >> 9) & 0x1
        count_field = (word >> 5) & 0xF
        target_addr = word & 0x1F

        flags = []
        if notify:
            flags.append("NOTIFY")
        if rst_tx:
            flags.append("RST_TX")
        if rst_rx:
            flags.append("RST_RX")
        flag_suffix = (" " + " ".join(flags)) if flags else ""

        if ctrl_op == 0b00:  # DONE
            if count_field != 0 or target_addr != 0:
                return None
            return f"DONE{flag_suffix}"

        if ctrl_op == 0b01:  # JMP_AL / GOTO
            if count_field != 0 or target_addr < 4 or target_addr >= self.MAX_MEMORY_WORDS:
                return None
            target_str = (
                f"@L_{target_addr:02X}"
                if target_addr in valid_label_addrs
                else f"{target_addr}"
            )
            return f"GOTO {target_str}{flag_suffix}"

        if ctrl_op == 0b10:  # JMP_CNT / LOOP
            if target_addr < 4 or target_addr >= self.MAX_MEMORY_WORDS:
                return None
            loop_count = count_field + 1
            target_str = (
                f"@L_{target_addr:02X}"
                if target_addr in valid_label_addrs
                else f"{target_addr}"
            )
            return f"LOOP {loop_count},{target_str}{flag_suffix}"

        return None

    def _collect_branch_targets(
        self, words: List[int], start_addr: int, end_addr: int
    ) -> Set[int]:
        """First pass: identifies branch targets within the disassembled address range."""
        targets: Set[int] = set()
        for addr in range(max(4, start_addr), end_addr):
            word = words[addr] & 0xFFFF
            seg_type = (word >> 14) & 0b11
            ctrl_op = (word >> 12) & 0b11
            if seg_type == 0b11 and ctrl_op in (0b01, 0b10):
                target = word & 0x1F
                if start_addr <= target < end_addr and target >= 4:
                    targets.add(target)
        return targets

    def decode_word(
        self, word: int, addr: int, valid_label_addrs: Optional[Set[int]] = None
    ) -> Optional[str]:
        """Decodes a single 16-bit word at the given word address (0..31)."""
        if not isinstance(word, int) or word < 0 or word > 0xFFFF:
            return None
        if addr < 0 or addr >= self.MAX_MEMORY_WORDS:
            return None

        if valid_label_addrs is None:
            valid_label_addrs = set()

        if addr == 0:
            return self._decode_cfg_clk(word)
        if addr == 1:
            return self._decode_cfg_pins(word)
        if addr == 2:
            return self._decode_cfg_pinmux(word)
        if addr == 3:
            return self._decode_cfg_reserved(word)

        seg_type = (word >> 14) & 0b11
        if seg_type == 0b00:
            return self._decode_const_seg(word)
        if seg_type == 0b01:
            return self._decode_data_seg(word)
        if seg_type == 0b10:
            return self._decode_wait_seg(word)
        if seg_type == 0b11:
            return self._decode_ctrl_seg(word, valid_label_addrs)
        return None

    def disassemble(
        self,
        words: List[int],
        start_addr: int = 0,
        count: Optional[int] = None,
        print_addr: Optional[bool] = None,
    ) -> Optional[List[str]]:
        """
        Disassembles a list of 16-bit OKPE words starting at `start_addr` for `count` words.
        Returns a list of OKPE syntax strings, or None if disassembly fails.
        """
        if not isinstance(words, list) or len(words) == 0:
            return None
        if start_addr < 0 or start_addr >= self.MAX_MEMORY_WORDS:
            return None
        if start_addr >= len(words):
            return None

        # Ignore words beyond 32 words of segment memory
        capped_words = words[: self.MAX_MEMORY_WORDS]

        if count is None:
            end_addr = len(capped_words)
        else:
            if count <= 0:
                return None
            end_addr = min(len(capped_words), start_addr + count, self.MAX_MEMORY_WORDS)
            if start_addr + count > len(capped_words):
                return None

        use_print_addr = self.print_addr if print_addr is None else print_addr
        branch_targets = self._collect_branch_targets(capped_words, start_addr, end_addr)

        statements: List[str] = []
        for addr in range(start_addr, end_addr):
            raw_word = capped_words[addr]
            stmt = self.decode_word(raw_word, addr, branch_targets)
            if stmt is None:
                return None

            if addr in branch_targets:
                if use_print_addr:
                    statements.append(f"0x{addr:02X}: @L_{addr:02X}: {stmt}")
                else:
                    statements.append(f"@L_{addr:02X}:")
                    statements.append(stmt)
            else:
                if use_print_addr:
                    statements.append(f"0x{addr:02X}: {stmt}")
                else:
                    statements.append(stmt)

        return statements


def parse_input_file(filepath: str) -> Optional[List[int]]:
    """Parses a file containing 16-bit integer values in hex or decimal format."""
    words: List[int] = []
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for raw_line in f:
                # Strip comments (// or ;)
                line = raw_line.split("//")[0].split(";")[0].strip()
                if not line:
                    continue
                for token in line.replace(",", " ").split():
                    # Expect a hexadecimal number here, no 0x prefix
                    val = int(token, 16)
                    if val < 0 or val > 0xFFFF:
                        return None
                    words.append(val)
    except (OSError, ValueError):
        return None
    return words if words else None


def parse_cli_args(argv: List[str]) -> Optional[Tuple[str, str, bool, int, Optional[int]]]:
    """
    Parses CLI invocation:
      okpe_dasm.py <file> [-o <ofile>] [-print-addr] [-addr <addr>] [-count <count>]
    """
    if len(argv) < 2:
        print(f"Usage: okpe_dasm.py <file> [-o <ofile>] [-print-addr] [-addr <addr>] [-count <count>]")
        return None

    filepath = None
    print_addr = False
    start_addr = 0
    output_file = None
    count: Optional[int] = None

    args = argv[1:] 
    while args:
        arg = args.pop(0)
        if arg == "-o":
            if args:
                output_file = args.pop(0) 
            else:
                print (f"Error: -o requires an argument")
                return None

        elif arg == "-print-addr":
            print_addr = True

        elif arg == "-addr":
            if args:
                try:
                    addr = args.pop(0)
                    if addr.lower().startswith("0x"):
                        start_addr = int(addr, 16) 
                    else:
                        start_addr = int(addr)
                except ValueError:
                    print (f"Invalid address argument")
                    return None
            else:
                print (f"-addr expects an argument")
                return None

        elif arg == "-count":
            if args:
                try:
                    count = int(args.pop(0))
                except ValueError:
                    print (f"Invalid count argument")
                    return None
            else:
                print (f"-count expects an argument")
                return None

        elif filepath is None and not arg.startswith("-"):
            filepath = arg

        else:
            print (f"Unknown argument to okpe_dasm: {arg}")
            return None

    if filepath is None:
        print (f"No input file given")
        return None
    return output_file, filepath, print_addr, start_addr, count


def main() -> int:
    parsed = parse_cli_args(sys.argv)
    if parsed is None:
        return 1

    output_file, filepath, print_addr, start_addr, count = parsed
    words = parse_input_file(filepath)
    if words is None:
        print (f"Failed to parse input file")
        return 1

    disasm = OKPEDisassembler(print_addr=print_addr)
    statements = disasm.disassemble(words, start_addr=start_addr, count=count)
    if statements is None:
        print (f"Failed to disassemble {filepath}")
        return 1

    if output_file is not None:
        with open(output_file, "w") as f:
            for line in statements:
                print(line, file=f);
    else:
        for line in statements:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
