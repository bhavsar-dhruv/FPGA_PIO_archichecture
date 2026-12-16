"""diag_nec.py: what does the engine's IR pin really see during one NEC frame?

The ESP32 (bridge, --port) sends frame 0x34/0xA2 on GPIO 26 -> JXADC pin 1 (engine pin 15).
At the same time the FPGA's built-in logic analyzer (--la, COM19) records that pin (channel 8).
The script compares every recorded level with the one that was sent and lists any differences.

    py diag_nec.py --port COM18 --la COM19
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "basys3_pio", "tools"))

import la_capture                      # noqa: E402
from bridge import Bridge             # noqa: E402
from protocols.p10_nec import frame   # noqa: E402

CH = 8          # logic analyzer channel for engine pin 15 (JXADC pin 1)
DIV = 249       # 1 sample per 5 us: 8192 samples = 41 ms (the frame's first 32 ms are enough)
TOL_US = 20


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="ESP32 bridge COM port")
    ap.add_argument("--la", default="COM19", help="Basys 3 COM port (logic analyzer)")
    args = ap.parse_args()

    import serial
    sent = frame(0x34, 0xA2)
    b = Bridge(args.port)
    b.gpio(26, "1")                                   # idle high
    with serial.Serial(args.la, 1_000_000, timeout=0.5) as la:
        la.reset_input_buffer()
        la.write(la_capture.config_bytes(CH, rising=False, now=False, div=DIV))
        time.sleep(0.2)                               # let the analyzer fill its pre-trigger part
        b.pulses(26, 0, sent)                         # the frame
        samples = la_capture.parse_dump(la.read, 5)
    b.close()

    period = 20 * (DIV + 1) / 1000.0                  # us per sample
    pre = len(samples) // 8
    levels, start = [], pre
    for i in range(pre + 1, len(samples)):
        if ((samples[i] >> CH) & 1) != ((samples[i - 1] >> CH) & 1):
            levels.append((((samples[i - 1] >> CH) & 1), (i - start) * period))
            start = i
    print(f"Recorded {len(levels)} complete levels after the trigger ({period:.0f} us per sample)\n")
    print(" #   level  sent (us)  seen (us)   note")
    bad = 0
    lv = 0
    for k, want in enumerate(sent):
        if k >= len(levels):
            print(f"{k:2d}   {lv}      {want:8.1f}      -       (beyond the recording)")
            break
        got_lv, got = levels[k]
        note = ""
        if got_lv != lv:
            note = "WRONG LEVEL (an extra edge happened earlier)"
        elif abs(got - want) > TOL_US:
            note = f"OFF by {got - want:+.0f} us"
        if note:
            bad += 1
        bit = (k - 2) // 2 if k >= 2 else None
        tag = "leader" if k < 2 else (f"bit {bit} {'mark' if k % 2 == 0 else 'space'}" if bit < 32 else "stop")
        if note or k < 4 or 16 <= k <= 22:
            print(f"{k:2d}   {got_lv}      {want:8.1f}   {got:8.1f}   {tag:15s} {note}")
        lv ^= 1
    print(f"\n{bad} level(s) differ from what the ESP32 was told to send.")
    print("Bit 8 is levels 18 (mark) and 19 (space).")


if __name__ == "__main__":
    main()
