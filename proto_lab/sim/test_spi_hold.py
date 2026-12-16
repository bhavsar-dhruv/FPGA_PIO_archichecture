"""Does a host that samples MISO slightly after the SCK rising edge read wrong bits?

An echo program (PULL -> MOV ISR, OSR -> PUSH) returns every word pushed to SM0. Each word is read back
by hosts that sample MISO just before the rising edge or 40, 80, 120 and 300 ns later.
    make COCOTB_TEST_MODULES=test_spi_hold
"""
import os
import sys

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lab"))
sys.path.insert(0, HERE)

from common import sim_load, Program                      # noqa: E402
from pio_asm import pull, mov, push, wrap                 # noqa: E402
from simenv import SimEnv, SimHost                        # noqa: E402

WORDS = [0xCB34, 0x5DA2, 0xED12, 0x0100, 0x0180, 0xFF00, 0x7F7F, 0x8080, 0x0B62, 0xAAAA, 0x5555]


@cocotb.test()
async def spi_read_hold(dut):
    env = SimEnv(dut, log=dut._log.info)
    await env.start()
    echo = Program([pull(), mov("isr", "osr"), push()], [(0, 3, wrap(0, 2)), (0, 4, 0)])
    await sim_load(env.host, echo)
    failures = {}
    for delay in (0, 40, 80, 120, 300):
        host = SimHost(env, half=25, gap_us=2, sample_delay_ns=delay)    # 1 MHz SCK, like the ESP32
        bad = []
        for w in WORDS:
            await env.host.push(0, [w])
            got = await host.read(0, 1, timeout_us=200)
            if got != [w]:
                reply = f"{got[0]:04X}" if got else "timeout"
                bad.append(f"{w:04X}->{reply}")
        if bad:
            failures[delay] = bad
        dut._log.info(f"MISO sampled {delay:3d} ns after SCK rises: "
                      f"{len(bad)} of {len(WORDS)} words wrong {bad}")
    assert not failures, f"SPI readback errors by sample delay in ns: {failures}"
