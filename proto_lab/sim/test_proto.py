"""Runs protocol cards on the engine RTL. In WSL:

    cd /mnt/c/Users/siddh/Desktop/asic/fpga/proto_lab/sim
    make PROTO=p12_quadrature            # one card
    make PROTO=p10_nec,p12_quadrature    # several
    make                                 # every card in lab/protocols

Each card's result is appended to RESULTS.md with path SIM.
"""

import importlib
import os
import sys

import cocotb

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lab"))
sys.path.insert(0, HERE)

from common import log_result  # noqa: E402
from simenv import SimEnv      # noqa: E402

SCALE = {"p10_nec": 20}         # time scaling for slow protocols (divider and device timing shrink together)


def cards():
    names = os.environ.get("PROTO", "")
    if names:
        return [n.strip() for n in names.split(",") if n.strip()]
    pdir = os.path.join(HERE, "..", "lab", "protocols")
    return sorted(f[:-3] for f in os.listdir(pdir) if f.startswith("p") and f.endswith(".py"))


@cocotb.test()
async def test_protocol_cards(dut):
    failed = []
    env = SimEnv(dut, log=dut._log.info)
    await env.start()
    for name in cards():
        card = importlib.import_module(f"protocols.{name}")
        scale = SCALE.get(name, 1)
        await env.reset(scale)
        dut._log.info(f"===== {card.NUMBER:02d} {card.NAME} (scale 1/{scale}) =====")
        obs = await card.sim(env)
        problems = card.check(obs)
        note = f"time scaled 1/{scale}" if scale > 1 else ""
        result = log_result(card, "SIM", "all cases", problems, card.build(scale), note)
        dut._log.info(f"{card.NAME}: {result}")
        for p in problems:
            dut._log.info(f"   problem: {p}")
        if any(not p.startswith("FINDING") for p in problems):
            failed.append(name)
    assert not failed, f"cards with problems: {failed} (see RESULTS.md)"
