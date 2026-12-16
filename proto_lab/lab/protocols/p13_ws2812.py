"""Survey row 13: WS2812B addressable LEDs, transmit side (older 800 kbit/s datasheet timing).

SM0 at full speed (1 tick = 20 ns). Each bit takes 62 ticks = 1.24 us:
    zero: high 21 ticks (0.42 us), low 41 (0.82 us)     datasheet 0.40 / 0.85 +- 0.15 us
    one : high 40 ticks (0.80 us), low 22 (0.44 us)     datasheet 0.80 / 0.45 +- 0.15 us
Without side-set, each bit value needs its own low "tail" so both paths take the same time.
Bits come MSB first from 16-bit words (GRB, 24 bits per pixel). After the last word, PULL blocks with the
line low: more than 50 us low latches the colours.
"""

from common import Program, bits_to_words
from pio_asm import out, set_, jmp, pull, pin_bases, execctrl, wrap

NUMBER, NAME, KIND = 13, "WS2812B LEDs", "output timing (transmit)"
ENGINE_PINS = {8: "DIN of the first LED"}
HARNESS = ("ESP32 RMT capture on GPIO 34 <- JC pin 1 (engine pin 8) measures every high and low time. "
           "No LEDs needed.")
REAL_PART = ("WS2812B strip or ring: 5 V and GND from an external 5 V supply (or the ESP32 5V pin for 1-8 LEDs), "
             "GND also to the Basys 3 GND, DIN <- JC pin 1. The 3.3 V data is below the LED's 3.5 V input "
             "threshold at 5 V supply: it often works, but a 74AHCT125 level shifter makes it reliable.")
EXPECTED = [
    "No side-set: each bit value needs its own tail; 10 instructions instead of PIO's 4",
    "Only 4 TX words = 64 bits = 2.67 pixels. Longer chains need the host to keep up at 800 kbit/s",
    "At 1 MHz SPI the ESP32 pushes one word in roughly 50 us, but a word lasts 19.8 us on the wire: "
    "gaps (underrun) are expected when streaming",
]

WIN = {0: (0.40, 0.85), 1: (0.80, 0.45)}   # nominal high, low (us)
TOL = 0.15
LATCH_US = 50


def build(scale=1):
    words = [
        out("x", 1),               # 0 next bit (MSB first)
        set_("pins", 1, d=19),     # 1 high, 20 ticks
        jmp(7, "!x"),              # 2 bit 0 -> short high
        set_("pins", 1, d=18),     # 3 bit 1: stay high 19 more (40 total)
        set_("pins", 0, d=19),     # 4 bit 1: low 20
        jmp(0, "!osre"),           # 5 more bits in this word
        jmp(9),                    # 6 word done -> PULL
        set_("pins", 0, d=31),     # 7 bit 0: low 32
        jmp(0, "!osre", d=7),      # 8 low 8 more; more bits -> 0
        pull(),                    # 9 next word (line stays low; >50 us = latch)
    ]
    return Program(words, [
        (0, 0, 1),
        (0, 1, pin_bases(set_base=8)),
        (0, 2, execctrl(set_count=1, out_shr=0)),
        (0, 3, wrap(0, 9)),
        (0, 4, 9),
    ])


def pixels_to_words(pixels):
    bits = []
    for g, r, b in pixels:
        for byte in (g, r, b):
            bits += [(byte >> (7 - i)) & 1 for i in range(8)]
    return bits_to_words(bits), bits


PIX_A = [(0x00, 0xFF, 0x00), (0xFF, 0x00, 0x00)]            # red, green (survey example)
PIX_B = [(i * 30, 255 - i * 30, (i * 77) & 0xFF) for i in range(8)]


def analyse(segments, expected_bits):
    """segments: [(level, us)]. Returns problems, decoded bits and timing stats."""
    seg = list(segments)
    while seg and seg[0][0] != 1:
        seg.pop(0)
    bits, problems, worst = [], [], 0.0
    gaps = []
    for i in range(0, len(seg) - 1, 2):
        (lh, h), (ll, low) = seg[i], seg[i + 1]
        b = 1 if h > 0.6 else 0
        bits.append(b)
        last = (len(bits) == len(expected_bits))
        nh, nl = WIN[b]
        worst = max(worst, abs(h - nh))
        if abs(h - nh) > TOL:
            problems.append(f"bit {len(bits) - 1}: high {h:.2f} us (want {nh}+-{TOL})")
        if not last:
            if low > LATCH_US:
                gaps.append(low)
                problems.append(f"bit {len(bits) - 1}: low {low:.1f} us: LEDs latch here (host underrun)")
            elif abs(low - nl) > TOL:
                gaps.append(low)
                worst = max(worst, abs(low - nl))
                if len([g for g in gaps]) <= 3:
                    problems.append(f"bit {len(bits) - 1}: low {low:.2f} us (want {nl}+-{TOL})")
            else:
                worst = max(worst, abs(low - nl))
    if seg and len(seg) % 2 == 1:      # a final high with no low recorded
        bits.append(1 if seg[-1][1] > 0.6 else 0)
    if bits[:len(expected_bits)] != expected_bits:
        problems.append(f"decoded {len(bits)} bits, {sum(a != b for a, b in zip(bits, expected_bits))} "
                        f"differ from the {len(expected_bits)} sent")
    if len(gaps) > 3:
        problems.append(f"{len(gaps)} low gaps out of tolerance in total, longest {max(gaps):.1f} us")
    return problems, bits, worst


# (name, pixels, preloaded?). Case B measures host bandwidth: its problems are FINDINGS, not failures.
CASES = [("A 2 pixels preloaded", PIX_A, True), ("B 8 pixels streamed by the host", PIX_B, False)]


def check(obs):
    p = []
    for name, pixels, preload in CASES:
        seg = obs.get(name)
        if not seg:
            p.append(f"{name}: nothing captured")
            continue
        _, bits = pixels_to_words(pixels)
        probs, _, worst = analyse(seg, bits)
        prefix = "" if preload else "FINDING: "
        if not preload and len(probs) > 3:          # keep the log short: summary + first two
            probs = probs[-1:] + probs[:2]
        p += [f"{prefix}{name}: {x}" for x in probs]
    return p


def _segments_from_edges(edges):
    seg = []
    for (t0, lv), (t1, _) in zip(edges, edges[1:]):
        seg.append((lv, (t1 - t0) / 1000.0))
    if edges:
        seg.append((edges[-1][1], 1000.0))     # the final level lasts "long"
    return seg


async def sim(env):
    from common import sim_load
    obs = {}
    for name, pixels, preload in CASES:
        words, _ = pixels_to_words(pixels)
        prog = build()
        host = env.host if preload else env.host_esp32       # case B: the ESP32's real SPI speed
        if preload:
            prog.preload = [(0, words)]
            rec = env.record(8)
            await sim_load(host, prog)
            await env.us(80 + 1.3 * len(words) * 16)
        else:
            prog.preload = [(0, words[:4])]
            prog.run_mask = 0
            await sim_load(host, prog)
            rec = env.record(8)
            await host.run(1)
            await host.push(0, words[4:])
            await env.us(150)
        env.stop_record(rec)
        obs[name] = _segments_from_edges(rec)
        probs, bits, worst = analyse(obs[name], pixels_to_words(pixels)[1])
        env.log(f"WS2812 {name}: {len(bits)} bits, worst timing error {worst * 1000:.0f} ns, "
                f"{len(probs)} problems")
    return obs


def hw(bridge, log):
    from common import hw_load
    obs = {}
    for name, pixels, preload in CASES:
        words, _ = pixels_to_words(pixels)
        prog = build()
        prog.preload = [(0, words[:4])]
        prog.run_mask = 0
        hw_load(bridge, prog)
        bridge.cap_arm(34, 200)
        if preload:
            bridge.run(1)
        else:
            bridge.cmd(f"rp 1 0 " + " ".join(f"{w:04X}" for w in words[4:]))   # run, then push at once
        obs[name] = bridge.cap_get(500)
        probs, bits, worst = analyse(obs[name], pixels_to_words(pixels)[1])
        log(f"WS2812 {name}: {len(bits)} bits, worst timing error {worst * 1000:.0f} ns, {len(probs)} problems")
        bridge.run(0)
    return obs
