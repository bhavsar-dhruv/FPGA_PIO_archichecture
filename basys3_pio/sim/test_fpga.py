"""Simulates exactly what pio_host.ino does, through the Basys 3 wrapper.

Python plays the ESP32: SPI mode 0 at 1 MHz on the Pmod JA pins.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge

HALF = 50          # 100 MHz board clock cycles per half SCK period -> SCK = 1 MHz

PROGRAM = [0xE001, 0x80A0, 0xE027, 0xE700, 0x6001, 0x0644, 0xE701,
           0x2020, 0xEA27, 0x4001, 0x0649, 0x4068, 0x8020]


class Esp32:
    def __init__(self, dut):
        self.dut = dut

    async def wait(self, n):
        await ClockCycles(self.dut.clk, n)
        await FallingEdge(self.dut.clk)

    async def xfer(self, data):
        d = self.dut
        d.JA_CS_N.value = 0
        await self.wait(HALF)
        out = []
        for byte in data:
            got = 0
            for i in range(7, -1, -1):
                d.JA_MOSI.value = (byte >> i) & 1
                await self.wait(HALF)
                got = (got << 1) | int(d.JA_MISO.value)
                d.JA_SCK.value = 1
                await self.wait(HALF)
                d.JA_SCK.value = 0
            out.append(got)
        await self.wait(HALF)
        d.JA_CS_N.value = 1
        await self.wait(4 * HALF)
        return out

    async def status(self):
        return (await self.xfer([0x06, 0x00]))[1]

    async def read(self, sm):
        r = await self.xfer([0x05, sm, 0, 0])
        return (r[2] << 8) | r[3]


@cocotb.test()
async def test_esp32_sketch_sequence(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())   # 100 MHz board clock
    dut.btnC.value = 1
    dut.JA_CS_N.value = 1
    dut.JA_SCK.value = 0
    dut.JA_MOSI.value = 0
    host = Esp32(dut)
    await host.wait(200)
    dut.btnC.value = 0
    await host.wait(200)

    # Step 1: link check (push 4 words to SM1, expect "SM1 TX full")
    await host.xfer([0x03, 0x00])
    st = await host.status()
    assert st == 0x00, f"status after reset is {st:#04x}, expected 0x00"
    for _ in range(4):
        await host.xfer([0x04, 0x01, 0x00, 0x00])
    st = await host.status()
    assert st & 0x04, f"status {st:#04x}: SM1 TX full not seen, link check would fail"
    dut._log.info(f"link check OK, status {st:#04x}")

    # Step 2 and 3: program and settings
    for a, ins in enumerate(PROGRAM):
        await host.xfer([0x01, a, ins >> 8, ins & 0xFF])
    for sm, sel, v in [(0, 0, 54), (0, 1, 0x0108), (0, 3, 0x0106), (0, 4, 0),
                       (1, 0, 54), (1, 1, 0x3C00), (1, 3, 0x070C), (1, 4, 7)]:
        await host.xfer([0x02, sm, sel, v >> 8, v & 0xFF])

    # Step 4: SM0 first, then both
    await host.xfer([0x03, 0x01])
    await host.wait(100_000)          # 1 ms
    await host.xfer([0x03, 0x03])
    await host.wait(100_000)
    assert (await host.status()) & 0x08 == 0, "SM1 received garbage while starting"

    # Step 5: "PIO!" through the loopback jumper
    for ch in b"PIO!":
        await host.xfer([0x04, 0x00, 0x00, ch])
    await host.wait(200_000)          # 2 ms
    got = []
    for _ in range(4):
        assert (await host.status()) & 0x08, f"only {len(got)} bytes came back: {got}"
        got.append(await host.read(1))
    dut._log.info(f"received {[hex(w) for w in got]}")
    assert got == list(b"PIO!"), f"received {got}, expected {list(b'PIO!')}"


# ---------------------------------------------------------------------------
# The built-in logic analyzer (fpga_la.v) + the laptop script's decoder
# ---------------------------------------------------------------------------
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import la_capture  # noqa: E402

LA_BIT = 100       # 1,000,000 baud = 100 cycles of the 100 MHz board clock


async def laptop_send(dut, data):
    for byte in data:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            dut.RsRx.value = bit
            await ClockCycles(dut.clk, LA_BIT)


async def laptop_receive(dut, out):
    while True:
        await FallingEdge(dut.RsTx)
        await ClockCycles(dut.clk, LA_BIT // 2)
        assert int(dut.RsTx.value) == 0, "bad start bit from the FPGA"
        byte = 0
        for i in range(8):
            await ClockCycles(dut.clk, LA_BIT)
            byte |= int(dut.RsTx.value) << i
        await ClockCycles(dut.clk, LA_BIT)
        assert int(dut.RsTx.value) == 1, "bad stop bit from the FPGA"
        out.append(byte)


@cocotb.test()
async def test_logic_analyzer(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.btnC.value = 1
    dut.JA_CS_N.value = 1
    dut.JA_SCK.value = 0
    dut.JA_MOSI.value = 0
    dut.RsRx.value = 1
    host = Esp32(dut)
    await host.wait(200)
    dut.btnC.value = 0
    await host.wait(200)

    received = []
    cocotb.start_soon(laptop_receive(dut, received))

    # Arm: trigger on CS_n (channel 0) falling, 1 sample per 200 ns (div = 9)
    div = 9
    await laptop_send(dut, la_capture.config_bytes(0, rising=False, now=False, div=div))
    await host.wait(1000)
    assert int(dut.led.value) >> 15 & 1, "LED 15 (armed) should be on"

    # The "ESP32" reads the status: CS_n falls -> trigger
    await host.xfer([0x06, 0x00])

    # Wait for 55 AA, depth, and 64 x 2 bytes (131 bytes x 10 us)
    await host.wait(140_000)
    data = bytes(received)
    pos = [0]

    def reader(n):
        chunk = data[pos[0]:pos[0] + n]
        pos[0] += len(chunk)
        return chunk

    samples = la_capture.parse_dump(reader, timeout_s=0.1)
    pre = len(samples) // 8
    assert len(samples) == 64
    assert samples[pre - 1] & 1 == 1 and samples[pre] & 1 == 0, \
        "the trigger sample must be the first one with CS_n low"

    # Decode MOSI on the recorded SCK rising edges: the first byte must be 0x06
    byte, n = 0, 0
    for a, b in zip(samples, samples[1:]):
        if not (a >> 1) & 1 and (b >> 1) & 1:          # SCK rises
            byte = (byte << 1) | ((b >> 2) & 1)        # MOSI
            n += 1
            if n == 8:
                break
    dut._log.info(f"logic analyzer: {n} SCK edges recorded, MOSI byte = {byte:#04x}")
    assert n == 8 and byte == 0x06, f"decoded {n} bits, byte {byte:#04x}, expected 0x06"

    t = la_capture.write_vcd(os.path.join(os.path.dirname(__file__), "la_test.vcd"),
                             samples, 20 * (div + 1), "cs_n")
    dut._log.info(f"wrote sim/la_test.vcd, trigger at {t} ns")

    # The same recording through the web-page viewer and its SPI decoder
    import la_view
    frames = la_view.write_html(os.path.join(os.path.dirname(__file__), "la_test.html"),
                                samples, 20 * (div + 1), la_capture.CHANNELS, "cs_n")
    dut._log.info(f"viewer decoded SPI frames: {[(f['mosi'], f['miso']) for f in frames]}")
    assert frames and frames[0]["mosi"][:1] == [0x06], "viewer did not decode the 0x06 command"


# ---------------------------------------------------------------------------
# Option A: the ESP32's own UART (115200 baud, separate clock) on the other end.
# Mirrors esp32/pio_uart_test/pio_uart_test.ino.
# ---------------------------------------------------------------------------
from cocotb.triggers import RisingEdge, Timer  # noqa: E402

ESP_BIT_PS = round(1e12 / 115200)      # 8680.6 ns per bit, the ESP32's UART
SPI_OVERHEAD = 1500                    # +15 us per SPI transaction (ESP32 library overhead)


class Esp32Slow(Esp32):
    async def xfer(self, data):
        r = await super().xfer(data)
        await self.wait(SPI_OVERHEAD)
        return r


async def esp_uart_send(dut, text):
    for ch in text.encode():
        for bit in [0] + [(ch >> i) & 1 for i in range(8)] + [1]:
            dut.ext_rx.value = bit
            await Timer(ESP_BIT_PS, unit="ps")


async def esp_uart_receive(dut, out):
    while True:
        await RisingEdge(dut.clk)
        if int(dut.JC.value) & 1:
            continue
        await Timer(ESP_BIT_PS // 2, unit="ps")
        if int(dut.JC.value) & 1:
            continue                                   # glitch
        byte = 0
        for i in range(8):
            await Timer(ESP_BIT_PS, unit="ps")
            byte |= (int(dut.JC.value) & 1) << i
        await Timer(ESP_BIT_PS, unit="ps")
        assert int(dut.JC.value) & 1, "engine TX: bad stop bit"
        out.append(byte)


@cocotb.test()
async def test_esp32_uart_option_a(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.btnC.value = 1
    dut.JA_CS_N.value = 1
    dut.JA_SCK.value = 0
    dut.JA_MOSI.value = 0
    dut.loopback.value = 0          # the jumper is removed
    dut.ext_rx.value = 1            # ESP32 UART TX idles high
    host = Esp32Slow(dut)
    await host.wait(200)
    dut.btnC.value = 0
    await host.wait(200)

    # Load and start exactly like the sketch
    await host.xfer([0x03, 0x00])
    for a, ins in enumerate(PROGRAM):
        await host.xfer([0x01, a, ins >> 8, ins & 0xFF])
    for sm, sel, v in [(0, 0, 54), (0, 1, 0x0108), (0, 3, 0x0106), (0, 4, 0),
                       (1, 0, 54), (1, 1, 0x3C00), (1, 3, 0x070C), (1, 4, 7)]:
        await host.xfer([0x02, sm, sel, v >> 8, v & 0xFF])
    await host.xfer([0x03, 0x01])
    await host.wait(200_000)
    await host.xfer([0x03, 0x03])
    await host.wait(200_000)

    esp_rx = []
    cocotb.start_soon(esp_uart_receive(dut, esp_rx))
    fpga_rx = []

    async def poll_fpga_rx():
        st = await host.status()
        while st & 0x08:
            fpga_rx.append(await host.read(1) & 0xFF)
            st = await host.status()
        return st

    async def push_char(c):
        while (await poll_fpga_rx()) & 0x01:
            pass
        await host.xfer([0x04, 0x00, 0x00, c])

    async def collect(want_fpga, want_esp, max_polls=400):
        for _ in range(max_polls):
            if len(fpga_rx) >= want_fpga and len(esp_rx) >= want_esp:
                return
            await poll_fpga_rx()

    # Test 1: engine TX -> ESP32
    for c in b"hello":
        await push_char(c)
    await collect(0, 5)
    assert bytes(esp_rx) == b"hello", f"test 1: ESP32 got {bytes(esp_rx)}"
    dut._log.info(f"test 1 engine TX -> ESP32 RX : {bytes(esp_rx)}")

    # Test 2: ESP32 -> engine RX
    esp_rx.clear()
    cocotb.start_soon(esp_uart_send(dut, "world"))
    await collect(5, 0)
    assert bytes(fpga_rx) == b"world", f"test 2: engine got {bytes(fpga_rx)}"
    dut._log.info(f"test 2 ESP32 TX -> engine RX : {bytes(fpga_rx)}")

    # Test 3: both at once
    fpga_rx.clear()
    esp_rx.clear()
    cocotb.start_soon(esp_uart_send(dut, "FULL-DUPLEX"))
    for c in b"both ways!!":
        await push_char(c)
    await collect(11, 11)
    dut._log.info(f"test 3 full duplex: engine RX {bytes(fpga_rx)}, ESP32 RX {bytes(esp_rx)}")
    assert bytes(fpga_rx) == b"FULL-DUPLEX", f"test 3a: engine got {bytes(fpga_rx)}"
    assert bytes(esp_rx) == b"both ways!!", f"test 3b: ESP32 got {bytes(esp_rx)}"


# ---------------------------------------------------------------------------
# HC-SR04 ultrasonic sensor driven by SM0. Mirrors esp32/pio_ultrasonic/pio_ultrasonic.ino.
# ---------------------------------------------------------------------------
SONAR = [0x80A0, 0xFF01, 0xE000, 0x20A0, 0xA02B, 0x00C7, 0x0008, 0x0045, 0xA0C9, 0x8020]


async def hcsr04(dut, state):
    """Sensor model: after a TRIG pulse of 10 us or more, ECHO goes high for distance x 58.3 us."""
    while True:
        await RisingEdge(dut.clk)
        if not (int(dut.JC.value) >> 2) & 1:          # TRIG = JC pin 3 = JC[2]
            continue
        t0 = cocotb.utils.get_sim_time("ns")
        while (int(dut.JC.value) >> 2) & 1:
            await RisingEdge(dut.clk)
        width = cocotb.utils.get_sim_time("ns") - t0
        state["trig_us"] = width / 1000
        if width < 10_000 or state["cm"] is None:      # too short, or nothing in front / unplugged
            continue
        await Timer(200, unit="us")                    # the sensor sends its 40 kHz burst first
        dut.echo.value = 1
        await Timer(round(state["cm"] * 58.3 * 1000), unit="ns")
        dut.echo.value = 0


@cocotb.test()
async def test_ultrasonic(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.btnC.value = 1
    dut.JA_CS_N.value = 1
    dut.JA_SCK.value = 0
    dut.JA_MOSI.value = 0
    dut.echo.value = 0
    host = Esp32Slow(dut)
    await host.wait(200)
    dut.btnC.value = 0
    await host.wait(200)

    # The encodings must match the assembler (pio_asm.py in the main repo)
    sys.path.insert(0, os.path.expanduser("~/asic/PIO_architecture/test"))
    from pio_asm import pull, set_, wait, mov, jmp, push, pin_bases, execctrl, wrap
    assert SONAR == [pull(), set_("pins", 1, d=31), set_("pins", 0), wait(1, "pin", 0),
                     mov("x", "null", "~"), jmp(7, "pin"), jmp(8), jmp(5, "x--"),
                     mov("isr", "x", "~"), push()]
    assert pin_bases(set_base=10, in_base=16) == 0x4140 and execctrl(jmp_pin=16) == 0x0781

    await host.xfer([0x03, 0x00])
    for a, ins in enumerate(SONAR):
        await host.xfer([0x01, a, ins >> 8, ins & 0xFF])
    for sel, v in [(0, 25), (1, 0x4140), (2, 0x0781), (3, 0x0009), (4, 0)]:
        await host.xfer([0x02, 0x00, sel, v >> 8, v & 0xFF])
    await host.xfer([0x03, 0x01])

    sensor = {"cm": None, "trig_us": 0}
    cocotb.start_soon(hcsr04(dut, sensor))

    async def measure(max_polls=200):
        await host.xfer([0x04, 0x00, 0x00, 0x01])          # "measure now"
        for _ in range(max_polls):
            if (await host.status()) & 0x02:                  # SM0 has data
                return await host.read(0)
            await host.wait(5_000)                            # poll every ~50 us
        return None

    for cm in (10, 50):
        sensor["cm"] = cm
        us = await measure()
        dut._log.info(f"sonar: object at {cm} cm -> echo {us} us -> {us / 58.3:.1f} cm "
                      f"(TRIG pulse {sensor['trig_us']:.1f} us)")
        assert us is not None, "no reading"
        assert abs(us - cm * 58.3) <= 3, f"echo {us} us, expected {cm * 58.3:.0f} us"
        assert 10 <= sensor["trig_us"] <= 20, f"TRIG pulse {sensor['trig_us']} us"
        await host.wait(100_000)

    # Unplugged sensor: no echo, no reading. The ESP32 then restarts SM0 (PC = 0) and carries on.
    sensor["cm"] = None
    assert await measure(max_polls=60) is None, "got a reading without an echo"
    await host.xfer([0x02, 0x00, 0x04, 0x00, 0x00])        # setting 4: PC = 0
    sensor["cm"] = 25
    us = await measure()
    dut._log.info(f"sonar: after a timeout and restart, 25 cm -> {us} us -> {us / 58.3:.1f} cm")
    assert us is not None and abs(us - 25 * 58.3) <= 3
