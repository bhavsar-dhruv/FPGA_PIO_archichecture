"""common.py: shared pieces for every protocol card.

A protocol card (protocols/pNN_name.py) defines:
    NUMBER, NAME, KIND           survey row, name, what it exercises
    ENGINE_PINS                  {engine pin: role}
    HARNESS                      how the ESP32 bridge plays the device (path 2), or None
    REAL_PART                    how to wire the real device (path 3), or None
    EXPECTED                     problems we expect from the engine's limits (before testing)
    build(scale=1) -> Program    program image and settings (scale shrinks time for simulation)
    async sim(env) -> obs        run on the simulated engine with a device model (path 1)
    hw(bridge, log) -> obs       run on the FPGA with the ESP32 as the device (path 2)
    check(obs) -> problems       the SAME checker for simulation and hardware ([] = pass)
                                 A problem starting with "FINDING:" is a measured limit of the engine
                                 (the experiment worked, the architecture fell short). It is logged but
                                 does not fail the card.
"""

import datetime
import os
import time
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "..", "RESULTS.md")

# Engine pin -> where it is on the Basys 3 and on the ESP32 harness
BOARD = {
    0: ("JB pin 1", "GPIO 25 (open-drain, 4.7k pull-up)"),
    1: ("JB pin 2", "GPIO 33 (open-drain, 4.7k pull-up)"),
    8: ("JC pin 1", "GPIO 34 (ESP32 input)"),
    9: ("JC pin 2", "GPIO 35 (ESP32 input)"),
    10: ("JC pin 3", "GPIO 32 (ESP32 input)"),
    15: ("JXADC pin 1", "GPIO 26 (ESP32 output)"),
    16: ("JXADC pin 2", "GPIO 27 (ESP32 output)"),
}
ESP_GPIO_FOR_PIN = {0: 25, 1: 33, 8: 34, 9: 35, 10: 32, 15: 26, 16: 27}


@dataclass
class Program:
    words: list
    settings: list                    # [(sm, sel, value)], applied in order; sel 4 sets the PC
    run_mask: int = 0x01
    preload: list = field(default_factory=list)   # [(sm, [words])] pushed while the SMs are stopped

    @property
    def size(self):
        return len(self.words)


def bits_to_words(bits):
    """List of 0/1, MSB first, into 16-bit words."""
    assert len(bits) % 16 == 0, "bit count must be a multiple of 16"
    words = []
    for i in range(0, len(bits), 16):
        w = 0
        for b in bits[i:i + 16]:
            w = (w << 1) | b
        words.append(w)
    return words


def signed16(w):
    return w - 0x10000 if w & 0x8000 else w


# ---------------------------------------------------------------------------
# Loading: identical steps on the simulated host and on the ESP32 bridge
# ---------------------------------------------------------------------------
# FINDING (found on hardware, 17 Dec): the host has no command to reset a state machine or empty its
# queues. Stopping and loading a new program keeps X, Y, ISR, OSR, queued words, IRQ flags and pin
# levels/directions from the previous program. Simulation hid this (it resets the chip before each card).
# Workaround: run this clean-up program on both SMs before every card, then read out stale RX words.
def _clean_program():
    from pio_asm import set_, mov, out, pull, jmp
    return [
        set_("x", 0),            # 0
        set_("y", 0),            # 1
        mov("isr", "null"),      # 2
        mov("osr", "null"),      # 3
        out("pindirs", 16),      # 4 release pins 0-15 (uio back to inputs)
        out("pins", 16),         # 5 outputs low
        pull(block=False),       # 6 empty the TX queue, one word per loop
        jmp(6),                  # 7
    ]


def _clean_settings():
    from pio_asm import pin_bases, execctrl, wrap
    return [(sm, sel, val) for sm in (0, 1)
            for sel, val in ((0, 1), (1, pin_bases(out_base=0)), (2, execctrl()), (3, wrap(0, 31)), (4, 0))]


def hw_clean(bridge):
    bridge.run(0)
    bridge.load(0, _clean_program())
    for sm, sel, val in _clean_settings():
        bridge.setting(sm, sel, val)
    bridge.run(3)
    time.sleep(0.005)
    bridge.run(0)
    stale = bridge.read(0, 8, 3) + bridge.read(1, 8, 3)
    bridge.clear_irq(3)
    return stale


async def sim_clean(host):
    await host.run(0)
    await host.load(0, _clean_program())
    for sm, sel, val in _clean_settings():
        await host.setting(sm, sel, val)
    await host.run(3)
    await host.env.us(20)
    await host.run(0)
    stale = await host.read(0, 8, timeout_us=20) + await host.read(1, 8, timeout_us=20)
    await host.clear_irq(3)
    return stale


def hw_load(bridge, prog):
    hw_clean(bridge)
    bridge.load(0, prog.words)
    for sm, sel, val in prog.settings:
        bridge.setting(sm, sel, val)
    for sm, words in prog.preload:
        bridge.push(sm, words)
    bridge.run(prog.run_mask)


async def sim_load(host, prog):
    await sim_clean(host)
    await host.load(0, prog.words)
    for sm, sel, val in prog.settings:
        await host.setting(sm, sel, val)
    for sm, words in prog.preload:
        await host.push(sm, words)
    await host.run(prog.run_mask)


# ---------------------------------------------------------------------------
# Results log (RESULTS.md), shared by simulation and hardware runs
# ---------------------------------------------------------------------------
def log_result(card, path, test, problems, prog, notes=""):
    first = not os.path.exists(RESULTS)
    with open(RESULTS, "a", encoding="utf-8") as f:
        if first:
            f.write("# Protocol lab results\n\n"
                    "Path: SIM = RTL simulation with a device model, ESP32 = FPGA + ESP32 playing the device, "
                    "REAL = FPGA + the real part.\n\n"
                    "| Date (UTC) | # | Protocol | Path | Test | Result | Words /32 | Problems and notes |\n"
                    "|---|---|---|---|---|---|---|---|\n")
        real = [p for p in problems if not p.startswith("FINDING")]
        result = "FAIL" if real else ("PASS + findings" if problems else "PASS")
        detail = "; ".join(problems) if problems else ""
        if notes:
            detail = (detail + "; " if detail else "") + notes
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
        f.write(f"| {stamp} | {card.NUMBER:02d} | {card.NAME} | {path} | {test} | {result} | "
                f"{prog.size} | {detail} |\n")
    return result
