import time
import ttboard.util.platform as platform


class OKPEHost:
    def __init__(self, tt, sys_clk_hz=5_000_000):
        self.tt = tt
        self.sys_clk_hz = sys_clk_hz
        # Conservative: >= 4 OKPE clocks per command strobe
        self.setup_us = max(2, (3_000_000 + sys_clk_hz - 1) // sys_clk_hz)
        self.hold_us = max(2, (4_000_000 + sys_clk_hz - 1) // sys_clk_hz)
        self.stb = 0
        platform.write_ui_in_byte(0)

    def _wait(self):
        time.sleep_us(self.hold_us)

    def _strobe(self, mode, payload):
        # Setup phase: present mode/payload with STB unchanged
        val = ((mode & 0x3) << 6) | (self.stb << 5) | (payload & 0x1F)
        platform.write_ui_in_byte(val)
        time.sleep_us(self.setup_us)

        # Strobe edge: toggle only bit 5, payload stays stable
        self.stb ^= 1
        val = ((mode & 0x3) << 6) | (self.stb << 5) | (payload & 0x1F)
        platform.write_ui_in_byte(val)
        self._wait()

    def set_base_addr(self, base_cmd, offset=0):
        self._strobe(0, base_cmd & 0x3)
        if offset & 0x10:
            self._strobe(0, 0x09)             # host_addr[4] = 1
        if offset & 0x0F:
            self._strobe(0, 0x10 | (offset & 0x0F))

    def _write_byte_autoinc(self, b):
        self._strobe(0b01, (b >> 4) & 0x0F)
        self._strobe(0b10, b & 0x0F)

    def load_int_list(self, words):
        self.set_base_addr(0)
        for w in words:
            w &= 0xFFFF
            self._write_byte_autoinc(w & 0xFF)
            self._write_byte_autoinc((w >> 8) & 0xFF)

    def write_tx_bytes(self, data, offset=0):
        self.set_base_addr(2, offset & 0x1F)
        for b in data:
            self._write_byte_autoinc(b & 0xFF)

    def read_status(self):
        v = platform.read_uo_out_byte()
        return {
            "pe_ready": v & 1,
            "pe_busy": (v >> 1) & 1,
            "pe_done": (v >> 2) & 1,
            "tx_buf_half": (v >> 3) & 1,
            "rx_buf_half": (v >> 4) & 1,
            "tx_half_sticky": (v >> 5) & 1,
            "rx_half_sticky": (v >> 6) & 1,
            "host_ack": (v >> 7) & 1,
        }

    def trigger_go(self, reconfig=False):
        self._strobe(0, 0x06 if reconfig else 0x04)

    def wait_done(self, timeout_ms=100):
        t0 = time.ticks_ms()
        while True:
            s = self.read_status()
            if s["pe_done"]:
                return s
            if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
                raise TimeoutError(f"OKPE timed out: {s}")
            time.sleep_us(50)

    def read_rx_bytes(self, length, offset=0):
        self.set_base_addr(3, offset & 0x1F)
        # Select RAM readback mode without toggling the strobe
        platform.write_ui_in_byte((0b11 << 6) | (self.stb << 5) | 0x01)
        self._wait()

        out = []
        for _ in range(length):
            out.append(platform.read_uo_out_byte())
            self._strobe(0b11, 0x01)          # auto-increment host_addr

        # Return to status mode
        platform.write_ui_in_byte((0b00 << 6) | (self.stb << 5))
        self._wait()
        return out
