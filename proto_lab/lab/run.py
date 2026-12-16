"""run.py: run protocol cards on the FPGA (path 2: ESP32 plays the device) from the laptop.

    py run.py list                                  what cards exist, their pins and wiring
    py run.py hw p12_quadrature --port COM5         run one card's cases on the board, check, log to RESULTS.md
    py run.py hw all --port COM5                    every card
    py run.py live p12_quadrature --port COM5       real-part mode, if the card has one (e.g. turn a real encoder)
    py run.py term --port COM5                      type bridge commands by hand (same as the Serial Monitor)

--port is the ESP32's COM port (not the Basys 3's COM19).
"""

import argparse
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from common import BOARD, log_result  # noqa: E402


def all_cards():
    pdir = os.path.join(HERE, "protocols")
    return sorted(f[:-3] for f in os.listdir(pdir) if f.startswith("p") and f.endswith(".py"))


def load(name):
    return importlib.import_module(f"protocols.{name}")


def cmd_list(_):
    for name in all_cards():
        c = load(name)
        prog = c.build()
        print(f"\n{c.NUMBER:02d} {c.NAME}  [{name}]  ({c.KIND}, {prog.size}/32 instructions)")
        for pin, role in c.ENGINE_PINS.items():
            where, esp = BOARD.get(pin, (f"engine pin {pin}", "-"))
            print(f"   engine pin {pin:2d} = {where:12s} <-> {esp:36s} : {role}")
        print(f"   ESP32 path : {c.HARNESS}")
        print(f"   real part  : {c.REAL_PART}")
        for e in c.EXPECTED:
            print(f"   expected   : {e}")


def cmd_hw(args):
    from bridge import Bridge
    names = all_cards() if args.card == "all" else [args.card]
    b = Bridge(args.port, verbose=args.verbose)
    worst = 0
    for name in names:
        c = load(name)
        print(f"\n===== {c.NUMBER:02d} {c.NAME} on the FPGA =====")
        obs = c.hw(b, print)
        problems = c.check(obs)
        result = log_result(c, "ESP32", "all cases", problems, c.build())
        print(f"{c.NAME}: {result}")
        for p in problems:
            print(f"   problem: {p}")
        if any(not p.startswith("FINDING") for p in problems):
            worst = 1
    b.close()
    sys.exit(worst)


def cmd_live(args):
    from bridge import Bridge
    c = load(args.card)
    if not hasattr(c, "live"):
        sys.exit(f"{args.card} has no live mode")
    b = Bridge(args.port, verbose=args.verbose)
    c.live(b, print)
    b.close()


def cmd_term(args):
    from bridge import Bridge, BridgeError
    b = Bridge(args.port)
    print("Connected. Type bridge commands (help for the list), or quit.")
    while True:
        try:
            line = input("pio> ").strip()
        except EOFError:
            break
        if line in ("quit", "exit"):
            break
        if not line:
            continue
        try:
            for out in b.cmd(line, timeout=10):
                print(out)
            print("ok")
        except (BridgeError, TimeoutError) as e:
            print(e)
    b.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("hw", "live"):
        p = sub.add_parser(name)
        p.add_argument("card")
        p.add_argument("--port", required=True)
        p.add_argument("--verbose", action="store_true", help="print every bridge command")
    p = sub.add_parser("term")
    p.add_argument("--port", required=True)
    args = ap.parse_args()
    {"list": cmd_list, "hw": cmd_hw, "live": cmd_live, "term": cmd_term}[args.cmd](args)


if __name__ == "__main__":
    main()
