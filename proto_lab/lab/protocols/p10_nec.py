"""Survey row 10: NEC infrared remote, receive side.

The engine reads the demodulated envelope from an IR receiver (TSOP/VS1838 style: idle HIGH, carrier burst = LOW).
SM0 measures the leader, then classifies each bit by sampling 844 us (1.5 x 562.5 us) after each mark ends:
still high = long space = 1. It packs 32 bits into 2 words (LSB first). A repeat code gives 0xFFFF.
The host checks the complements (address ^ ~address == 0xFF, same for the command).
"""

import time

from common import Program
from pio_asm import wait, set_, jmp, mov, push, in_, pin_bases, execctrl, wrap

NUMBER, NAME, KIND = 10, "NEC IR receive", "pulse timing (receive)"
ENGINE_PINS = {15: "IR receiver output (idle high, mark = low)"}
HARNESS = ("ESP32 RMT plays the IR receiver: GPIO 26 -> JXADC pin 1 (engine pin 15). "
           "No IR parts needed: the ESP32 sends the envelope directly as a logic signal.")
REAL_PART = ("38 kHz IR receiver (VS1838B / TSOP38238) at 3.3 V: VCC -> Pmod 3V3, GND -> GND, "
             "OUT -> JXADC pin 1. Any NEC remote (most cheap Arduino kit remotes are NEC).")
EXPECTED = [
    "WAIT has no timeout: a truncated frame leaves SM0 inside the bit loop, so the next frame is misread",
    "Only 4 RX words: if the host stops reading, PUSH blocks after 2 frames and later frames are lost",
    "Complement check and repeat logic run on the host",
]

TICK_US = 56.24          # divider 2812 at 50 MHz: 1 NEC unit (562.5 us) = 10 ticks


def build(scale=1):
    words = [
        wait(1, "pin", 0),            # 0  idle (high)
        wait(0, "pin", 0),            # 1  a mark begins
        set_("x", 2, d=31),           # 2  \ 128 ticks = 7.2 ms
        jmp(3, "x--", d=31),          # 3  /
        jmp(0, "pin"),                # 4  already high again: not a 9 ms leader
        wait(1, "pin", 0),            # 5  leader ends
        set_("x", 1, d=22),           # 6  \ 46 ticks = 2.59 ms into the space
        jmp(7, "x--", d=10),          # 7  /
        jmp(12, "pin"),               # 8  still space (4.5 ms): a full frame
        mov("isr", "null", "~"),      # 9  space was 2.25 ms: repeat code -> 0xFFFF
        push(),                       # 10
        jmp(0),                       # 11
        set_("y", 1),                 # 12 two words
        set_("x", 15),                # 13 16 bits each
        wait(0, "pin", 0),            # 14 data mark begins
        wait(1, "pin", 0, d=14),      # 15 mark ends; wait 15 ticks = 844 us
        in_("pins", 1),               # 16 still high = long space = 1
        jmp(14, "x--"),               # 17 next bit: WAIT 0 runs 2 ticks later, before a short space ends
        # Word done. The word bookkeeping is done INSIDE the next mark (10 ticks long), so it can
        # never make the program miss that mark. (First version did it before WAIT 0 and lost a bit.)
        wait(0, "pin", 0),            # 18 next mark begins (bit 16, or the final stop mark)
        push(),                       # 19
        set_("x", 15),                # 20
        jmp(15, "y--"),               # 21 word 2 still to come: go wait for this mark's end. Else wrap to 0
    ]
    div = round(2812 / scale)
    return Program(words, [
        (0, 0, div),
        (0, 1, pin_bases(in_base=15)),
        (0, 2, execctrl(jmp_pin=15)),
        (0, 3, wrap(0, 21)),
        (0, 4, 0),
    ])


# ---------------------------------------------------------------------------
# Device: the envelope an IR receiver outputs (list of microseconds, starting LOW)
# ---------------------------------------------------------------------------
def frame(addr, cmd, raw=None, nbits=32):
    data = raw if raw is not None else [addr, addr ^ 0xFF, cmd, cmd ^ 0xFF]
    bits = [(data[i // 8] >> (i % 8)) & 1 for i in range(32)][:nbits]
    d = [9000, 4500]
    for b in bits:
        d += [562.5, 1687.5 if b else 562.5]
    d.append(562.5)                   # final mark, then the line goes high
    return d


def repeat_code():
    return [9000, 2250, 562.5]


CASES = [
    ("A frame 0x34/0xA2", frame(0x34, 0xA2), 2),
    ("B repeat code", repeat_code(), 1),
    ("C 1 ms glitch", [1000], 0),
    ("D wrong complement", frame(0, 0, raw=[0x34, 0x00, 0xA2, 0x5D]), 2),
    ("E truncated (20 bits) then valid 0x10/0x55", frame(0, 0, raw=[0x12, 0xED, 0x40, 0xBF], nbits=20), 2),
]
GAP_US = 40000                        # silence between test frames


def decode(w1, w2):
    a, na, c, nc = w1 & 0xFF, w1 >> 8, w2 & 0xFF, w2 >> 8
    return a, c, (a ^ na) == 0xFF and (c ^ nc) == 0xFF


def check(obs):
    p = []
    a = obs.get("A frame 0x34/0xA2", [])
    if a != [0xCB34, 0x5DA2]:
        p.append(f"A: got {[hex(w) for w in a]}, expected ['0xcb34', '0x5da2']")
    if obs.get("B repeat code") != [0xFFFF]:
        p.append(f"B: got {[hex(w) for w in obs.get('B repeat code', [])]}, expected ['0xffff']")
    if obs.get("C 1 ms glitch"):
        p.append(f"C: glitch produced words {[hex(w) for w in obs['C 1 ms glitch']]}")
    d = obs.get("D wrong complement", [])
    if len(d) != 2 or decode(*d)[2]:
        p.append(f"D: host should reject {[hex(w) for w in d]} (complement mismatch)")
    e = obs.get("E truncated (20 bits) then valid 0x10/0x55", [])
    if e != [0xEF10, 0xAA55]:
        p.append(f"FINDING: E: after a truncated frame the next valid frame came out as {[hex(w) for w in e]} "
                 "(expected ['0xef10', '0xaa55']): WAIT has no timeout, so SM0 stayed inside the bit loop")
    return p


# ---------------------------------------------------------------------------
# Path 1: simulation
# ---------------------------------------------------------------------------
async def sim(env):
    from common import sim_load
    s = env.scale
    await sim_load(env.host, build(s))
    env.drive(15, 1)
    await env.us(200)
    obs = {}
    for name, durations, nwords in CASES:
        # Host recovery before each case (PC = 0), then a quiet gap as between real key presses.
        # (Resetting at the moment a leader starts would miss it: the first tick comes 1 tick later.)
        await env.host.setting(0, 4, 0)
        await env.us(GAP_US / s)
        if name.startswith("E"):
            # truncated frame, a pause, then a valid frame (no host recovery in between)
            await env.wave(15, 0, [d / s for d in durations])
            await env.us(GAP_US / s)
            durations = frame(0x10, 0x55)
        await env.wave(15, 0, [d / s for d in durations])
        await env.us(GAP_US / s)
        obs[name] = await env.host.read(0, 2, timeout_us=2000)
        env.log(f"NEC {name}: {[hex(w) for w in obs[name]]}")
    return obs


# ---------------------------------------------------------------------------
# Path 2: FPGA + ESP32 (RMT on GPIO 26 plays the IR receiver)
# ---------------------------------------------------------------------------
def hw(bridge, log):
    from common import hw_load
    # GPIO 26 to the RMT before loading (idle high). Starting the RMT later, inside the first frame,
    # would add ~1.1 ms of low to that frame's leader.
    bridge.pulses(26, 0, [1])
    hw_load(bridge, build(1))
    obs = {}
    for name, durations, nwords in CASES:
        bridge.setting(0, 4, 0)               # host recovery (PC = 0), then a quiet gap
        time.sleep(GAP_US / 1e6)
        if name.startswith("E"):
            bridge.pulses(26, 0, durations)
            time.sleep(GAP_US / 1e6)          # the line stays high after the frame's last mark
            durations = frame(0x10, 0x55)
        bridge.pulses(26, 0, durations)
        obs[name] = bridge.read(0, 2, 150)
        log(f"NEC {name}: {[hex(w) for w in obs[name]]}")
    return obs
