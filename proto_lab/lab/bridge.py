"""bridge.py: Python side of esp32/pio_bridge. Sends text commands over the ESP32's USB serial port.

Usage:
    from bridge import Bridge
    b = Bridge("COM5")
    b.load(0, [0xE001, 0x80A0])
    print(b.status())
"""

import time


class BridgeError(RuntimeError):
    pass


class Bridge:
    def __init__(self, port, baud=115200, verbose=False):
        import serial  # pyserial
        try:
            self.ser = serial.Serial(port, baud, timeout=0.1)
        except serial.SerialException as e:
            if "denied" in str(e).lower() or "PermissionError" in str(e):
                raise SystemExit(f"{port} is in use by another program. Close the Arduino IDE Serial Monitor "
                                 f"(or the whole Arduino IDE) and any other terminal on {port}, then try again.")
            if "FileNotFoundError" in str(e) or "cannot find" in str(e).lower():
                raise SystemExit(f"{port} does not exist. Check the ESP32's port in Device Manager > Ports.")
            raise
        self.verbose = verbose
        time.sleep(0.3)                       # opening the port can reset the ESP32
        self.ser.reset_input_buffer()
        self._wait_ready()

    def _wait_ready(self, seconds=4.0):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if self.cmd("ping", timeout=0.5):
                    return
            except (BridgeError, TimeoutError):
                time.sleep(0.2)
                self.ser.reset_input_buffer()
        raise TimeoutError("the ESP32 does not answer: is pio_bridge uploaded, and is this its COM port?")

    def close(self):
        self.ser.close()

    def cmd(self, text, timeout=3.0):
        """Send one command. Returns the response lines (without the final 'ok')."""
        if self.verbose:
            print(">", text)
        self.ser.write((text + "\n").encode())
        lines, end = [], time.time() + timeout
        buf = b""
        while time.time() < end:
            buf += self.ser.read(256)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                s = raw.decode(errors="replace").strip()
                if not s:
                    continue
                if self.verbose:
                    print("<", s)
                if s == "ok":
                    return lines
                if s.startswith("err"):
                    raise BridgeError(f"{text!r}: {s}")
                lines.append(s)
        raise TimeoutError(f"no 'ok' for {text!r} (got {lines})")

    # ----- engine (SPI host) -----
    def xfer(self, data):
        r = self.cmd("x " + " ".join(f"{b:02X}" for b in data))
        return [int(t, 16) for t in r[-1].split()[1:]]

    def load(self, addr, words):
        for i in range(0, len(words), 16):
            chunk = words[i:i + 16]
            self.cmd(f"load {addr + i} " + " ".join(f"{w:04X}" for w in chunk))

    def setting(self, sm, sel, value):
        self.cmd(f"set {sm} {sel} {value:04X}")

    def run(self, mask):
        self.cmd(f"run {mask:X}")

    def push(self, sm, words):
        for i in range(0, len(words), 32):
            self.cmd(f"push {sm} " + " ".join(f"{w:04X}" for w in words[i:i + 32]))

    def read(self, sm, n, ms):
        r = self.cmd(f"read {sm} {n} {ms}", timeout=ms / 1000 + 3)
        return [int(t, 16) for t in r[-1].split()[1:]]

    def status(self):
        return int(self.cmd("status")[-1].split()[1], 16)

    def clear_irq(self, mask):
        self.cmd(f"clrirq {mask:X}")

    # ----- device (protocol peer) -----
    def pulses(self, gpio, first_level, durations_us):
        """Drive a pulse train with the RMT. Levels alternate, starting at first_level."""
        self.cmd(f"pulses {gpio} {first_level} " + " ".join(f"{d:.1f}" for d in durations_us), timeout=8)

    def cap_arm(self, gpio, idle_us):
        self.cmd(f"cap {gpio} {idle_us}")

    def cap_get(self, ms=1000):
        """Returns a list of (level, microseconds)."""
        r = self.cmd(f"capget {ms}", timeout=ms / 1000 + 3)
        out = []
        for t in r[-1].split()[1:]:
            lv, us = t.split(":")
            out.append((int(lv), float(us)))
        return out

    def gpio(self, pin, mode):
        r = self.cmd(f"gpio {pin} {mode}")
        if mode == "in":
            return int(r[-1].split()[1])
        return None

    def quad(self, states, step_us):
        self.cmd(f"quad {states} {step_us}", timeout=10)
