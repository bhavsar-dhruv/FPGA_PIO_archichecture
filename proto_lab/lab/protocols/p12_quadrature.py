"""Survey row 12: quadrature A/B incremental encoder.

SM0 keeps the position in Y (16-bit, two's complement). Each loop it builds index = old_state<<2 | new_state
in ISR and jumps into a 16-entry table with MOV PC, ISR: +1, -1, no change, or invalid (a diagonal step,
which raises IRQ flag 0 and leaves the position unchanged). After every step it pushes Y with PUSH noblock,
so the RX queue always holds recent positions: the host reads 6 words and keeps the last one.
State digit = A + 2*B (A = engine pin 15, B = pin 16). Positive direction (A,B): 00 -> 01 -> 11 -> 10,
which is the digit sequence 0 -> 2 -> 3 -> 1.
"""

from common import Program, signed16
from pio_asm import jmp, mov, push, out, in_, irq, pin_bases, execctrl, wrap

NUMBER, NAME, KIND = 12, "Quadrature A/B", "two-input state tracking"
ENGINE_PINS = {15: "A", 16: "B"}
HARNESS = "ESP32 GPIO 26 -> JXADC pin 1 (A), GPIO 27 -> JXADC pin 2 (B), driven by the 'quad' command."
REAL_PART = ("KY-040 rotary encoder: + -> Pmod 3V3 (not 5 V), GND -> GND, CLK -> JXADC pin 1 (A), "
             "DT -> JXADC pin 2 (B). Its contacts bounce: expect some invalid-transition flags.")
EXPECTED = [
    "The 16-entry jump table plus counter code uses all 32 instruction slots: nothing else fits beside it",
    "The host cannot ask for 'the current position'. PUSH noblock keeps the queue full of recent values, "
    "so the host must read 5+ words to get a fresh one",
    "Y is 16-bit: position wraps at +32767 / -32768",
]

UPDATE, SAMPLE, INC, DEC, INVALID, INIT = 16, 18, 22, 26, 28, 30
FWD, REV = "0231", "0132"


def build(scale=1):
    action = {}
    for idx in (2, 11, 13, 4):
        action[idx] = INC
    for idx in (8, 14, 7, 1):
        action[idx] = DEC
    for idx in (0, 5, 10, 15):
        action[idx] = UPDATE
    for idx in (3, 12, 6, 9):
        action[idx] = INVALID
    words = [jmp(action[i]) for i in range(16)]   # 0-15: jump table
    words += [
        mov("isr", "y"),          # 16 UPDATE: report the position
        push(block=False),        # 17
        out("isr", 2),            # 18 SAMPLE: ISR = old state (2 bits from OSR)
        in_("pins", 2),           # 19 ISR = old << 2 | new
        mov("osr", "isr"),        # 20 remember it (the low 2 bits are the new state)
        mov("pc", "isr"),         # 21 jump into the table
        mov("y", "y", "~"),       # 22 INC: Y = ~(~Y - 1) = Y + 1
        jmp(24, "y--"),           # 23
        mov("y", "y", "~"),       # 24
        jmp(UPDATE),              # 25
        jmp(UPDATE, "y--"),       # 26 DEC: Y = Y - 1
        jmp(UPDATE),              # 27
        irq(0),                   # 28 INVALID: flag it, position unchanged
        jmp(UPDATE),              # 29
        in_("pins", 2),           # 30 INIT: current state becomes the "old" state
        mov("osr", "isr"),        # 31 then wrap to 0 -> table entry 0 -> UPDATE
    ]
    assert len(words) == 32
    return Program(words, [
        (0, 0, 1),
        (0, 1, pin_bases(in_base=15)),
        (0, 2, execctrl(out_shr=1, in_shr=0)),
        (0, 3, wrap(0, 31)),
        (0, 4, INIT),
    ])


# (name, state digits after the start state 0, expected position, expect the invalid flag set)
#   A: 0-2-3-1 then 9 x (0-2-3-1) then 0         = 3 + 36 + 1 = +40          -> 40
#   B: 0-1-3-2 then 2 x (0-1-3-2) then 0         = -(3 + 8 + 1) = -12        -> 28
#   C: 0-2-0-2-3 (+1 -1 +1 +1), then 3->0 is a diagonal: flagged, no count  -> 30, flag set
#   D: 0-2                                       = +1 (flag stays set)       -> 31, flag set
CASES = [
    ("A forward 10 cycles", "231" + FWD * 9 + "0", 40, False),
    ("B reverse 3 cycles", "132" + REV * 2 + "0", 28, False),
    ("C bounce, then a diagonal 3->0", "20230", 30, True),
    ("D one step forward", "2", 31, True),
]


def check(obs):
    p = []
    for name, _, want, want_irq in CASES:
        got = obs.get(name)
        if got is None:
            p.append(f"{name}: no reading")
            continue
        pos, irq_set = got
        if pos != want:
            p.append(f"{name}: position {pos}, expected {want}")
        if irq_set != want_irq:
            p.append(f"{name}: invalid-transition flag {'set' if irq_set else 'clear'}, "
                     f"expected {'set' if want_irq else 'clear'}")
    return p


async def _latest(host):
    words = await host.read(0, 6, timeout_us=200)
    return signed16(words[-1]) if words else None


async def sim(env):
    from common import sim_load
    env.drive(15, 0)
    env.drive(16, 0)
    await env.us(5)
    await sim_load(env.host, build())
    await env.us(5)
    obs = {}
    for name, states, _, _ in CASES:
        for ch in states:
            v = int(ch)
            env.drive(15, v & 1)
            env.drive(16, (v >> 1) & 1)
            await env.us(2)
        await env.us(5)
        pos = await _latest(env.host)
        irq_set = bool(await env.host.status() & 0x10)
        obs[name] = (pos, irq_set)
        env.log(f"QUAD {name}: position {pos}, invalid flag {irq_set}")
    await env.host.clear_irq(1)
    return obs


def hw(bridge, log):
    from common import hw_load
    bridge.quad("0", 100)
    hw_load(bridge, build())
    obs = {}
    for name, states, _, _ in CASES:
        bridge.quad(states, 200)
        words = bridge.read(0, 6, 50)
        pos = signed16(words[-1]) if words else None
        irq_set = bool(bridge.status() & 0x10)
        obs[name] = (pos, irq_set)
        log(f"QUAD {name}: position {pos}, invalid flag {irq_set}")
    bridge.clear_irq(1)
    return obs


def live(bridge, log, seconds=30):
    """Real encoder: print the position while you turn it."""
    import time
    from common import hw_load
    hw_load(bridge, build())
    end = time.time() + seconds
    last = None
    while time.time() < end:
        words = bridge.read(0, 6, 20)
        if words:
            pos = signed16(words[-1])
            st = bridge.status()
            if pos != last:
                log(f"position {pos:6d}   invalid-transition flag {'SET' if st & 0x10 else '-'}")
                last = pos
        time.sleep(0.05)
