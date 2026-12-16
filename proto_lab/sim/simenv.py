"""simenv.py: the simulated board around the engine RTL (tt_um_SiddMadeUp_pio inside test/tb.v).

Engine pins:  15-19 = ui[3..7] (inputs the device drives)   8-14 = uo[0..6] (outputs)
              0-7   = uio (open-drain or push-pull; pull-ups modelled: a line is low if anyone pulls it low)
Host SPI:     ui[0] CS_n, ui[1] SCK, ui[2] MOSI, uo[7] MISO  (same commands as the ESP32 bridge)
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

CLK_NS = 20


class SimHost:
    """The host (RP2350 / ESP32) on the SPI pins. half = clocks per half SCK period, gap_us after each transaction."""

    def __init__(self, env, half=4, gap_us=0.2, sample_delay_ns=0):
        # sample_delay_ns > 0: the host reads MISO this long AFTER the SCK rising edge, like a real
        # SPI master whose input path is slower than the ideal one (0 = sample just before the edge).
        self.env, self.half, self.gap_us, self.sample_delay_ns = env, half, gap_us, sample_delay_ns

    async def xfer(self, data):
        e = self.env
        e.set_ui(0, 0)
        await e.cycles(self.half)
        out = []
        for byte in data:
            got = 0
            for i in range(7, -1, -1):
                e.set_ui(2, (byte >> i) & 1)
                await e.cycles(self.half)
                if self.sample_delay_ns:
                    e.set_ui(1, 1)
                    await Timer(self.sample_delay_ns, unit="ns")
                    got = (got << 1) | ((int(e.dut.uo_out.value) >> 7) & 1)
                    await e.cycles(self.half)
                else:
                    got = (got << 1) | ((int(e.dut.uo_out.value) >> 7) & 1)
                    e.set_ui(1, 1)
                    await e.cycles(self.half)
                e.set_ui(1, 0)
            out.append(got)
        await e.cycles(self.half)
        e.set_ui(0, 1)
        await e.us(self.gap_us)
        return out

    async def load(self, addr, words):
        for i, w in enumerate(words):
            await self.xfer([0x01, addr + i, w >> 8, w & 0xFF])

    async def setting(self, sm, sel, v):
        await self.xfer([0x02, sm, sel, v >> 8, v & 0xFF])

    async def run(self, mask):
        await self.xfer([0x03, mask])

    async def status(self):
        return (await self.xfer([0x06, 0]))[1]

    async def clear_irq(self, mask):
        await self.xfer([0x07, mask])

    async def push(self, sm, words):
        full = 0x04 if sm else 0x01
        for w in words:
            while (await self.status()) & full:
                pass
            await self.xfer([0x04, sm, w >> 8, w & 0xFF])

    async def read(self, sm, n, timeout_us=1000):
        """Collect up to n words, polling until timeout_us passes without reaching n."""
        bit = 0x08 if sm else 0x02
        out = []
        start = cocotb.utils.get_sim_time("ns")
        while len(out) < n and cocotb.utils.get_sim_time("ns") - start < timeout_us * 1000:
            if (await self.status()) & bit:
                r = await self.xfer([0x05, sm, 0, 0])
                out.append((r[2] << 8) | r[3])
        return out


class SimEnv:
    def __init__(self, dut, scale=1, log=print):
        self.dut, self.scale, self.log = dut, scale, log
        self.ui = 0b00000001                   # CS_n high
        self.peer_low = 0                      # uio lines the device pulls low
        self.host = SimHost(self)
        self.host_esp32 = SimHost(self, half=25, gap_us=15)   # 1 MHz SPI + ESP32 library overhead
        self._recs = []

    async def start(self):
        d = self.dut
        cocotb.start_soon(Clock(d.clk, CLK_NS, unit="ns").start())
        d.ena.value = 1
        d.ui_in.value = self.ui
        d.uio_in.value = 0xFF
        d.rst_n.value = 0
        cocotb.start_soon(self._board())
        await self.cycles(10)
        d.rst_n.value = 1
        await self.cycles(10)

    async def reset(self, scale=1):
        """Idle pins for the next card. The CHIP IS NOT RESET, exactly like the real board between cards:
        whatever the previous card left in the engine is still there (the loader's clean-up handles it)."""
        self.scale = scale
        self.ui = 0b00000001
        self.dut.ui_in.value = self.ui
        self.peer_low = 0
        self._recs.clear()
        await self.cycles(10)

    async def _board(self):
        """Every clock: resolve the uio lines and record watched pins."""
        d = self.dut
        while True:
            await FallingEdge(d.clk)
            oe = int(d.uio_oe.value)
            drv = int(d.uio_out.value)
            line = 0
            for i in range(8):
                v = (drv >> i) & 1 if (oe >> i) & 1 else 1
                if (self.peer_low >> i) & 1:
                    v = 0
                line |= v << i
            d.uio_in.value = line
            if self._recs:
                t = cocotb.utils.get_sim_time("ns")
                for rec in self._recs:
                    lv = self.level(rec.pin)
                    if not rec or rec[-1][1] != lv:
                        rec.append((t, lv))

    # ----- time -----
    async def cycles(self, n):
        await ClockCycles(self.dut.clk, n)
        await FallingEdge(self.dut.clk)

    async def us(self, x):
        await Timer(max(1, round(x * 1000)), unit="ns")

    # ----- pins -----
    def set_ui(self, bit, v):
        self.ui = (self.ui & ~(1 << bit)) | ((v & 1) << bit)
        self.dut.ui_in.value = self.ui

    def drive(self, pin, v):
        """Device drives an engine input pin 15-19."""
        assert 15 <= pin <= 19
        self.set_ui(pin - 12, v)

    def od(self, pin, low):
        """Device pulls an open-drain line (engine pin 0-7) low, or releases it."""
        self.peer_low = (self.peer_low & ~(1 << pin)) | ((1 if low else 0) << pin)

    def level(self, pin):
        if pin <= 7:
            return (int(self.dut.uio_in.value) >> pin) & 1
        if pin <= 14:
            return (int(self.dut.uo_out.value) >> (pin - 8)) & 1
        return (self.ui >> (pin - 12)) & 1

    async def wave(self, pin, first, durations_us):
        """Drive pin through levels alternating from `first`; afterwards it stays at the other level."""
        lv = first
        for d in durations_us:
            self.drive(pin, lv)
            await self.us(d)
            lv ^= 1
        self.drive(pin, lv)

    # ----- recording -----
    def record(self, pin):
        rec = _Rec(pin)
        self._recs.append(rec)
        return rec

    def stop_record(self, rec):
        self._recs.remove(rec)


class _Rec(list):
    def __init__(self, pin):
        super().__init__()
        self.pin = pin
