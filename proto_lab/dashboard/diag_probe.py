"""diag_probe.py: why does a workbench probe fail on the board?

Runs the workbench's own hardware transaction for each protocol number given, with the FPGA's logic analyzer
recording the engine's input pin (P15) at the same time. Prints the expected and returned words, then every
level the ESP32 was told to send next to what really arrived on the pin.

    cd fpga\\proto_lab\\dashboard
    py -B diag_probe.py --port COM18 --la COM19 8 5 18
"""
import argparse
import inspect
from contextlib import closing

import serial

import instrument
from instrument import Instrument, transaction
from profiles import build, CARDS, decode

LANE = 'DATA · P15'


def compare(sent, seen, period):
    """sent/seen: lists of (level, us). Returns printable rows and the number of bad levels."""
    tol = max(3 * period, 2.0)
    while seen and seen[0][0] == 1:          # idle high before the frame (pre-trigger part)
        seen = seen[1:]
    rows, bad = [], 0
    for k, (lv, want) in enumerate(sent):
        if k >= len(seen):
            rows.append((k, lv, want, None, 'not recorded (beyond the analyzer window or missing)'))
            bad += 1
            break
        glv, got = seen[k]
        note = ''
        if glv != lv:
            note = 'WRONG LEVEL (an extra or missing edge before this)'
        elif abs(got - want) > tol and k < len(sent) - 1:
            note = f'OFF by {got - want:+.1f} us'
        if note:
            bad += 1
        rows.append((k, lv, want, got, note))
    return rows, bad, tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', required=True, help='ESP32 bridge COM port')
    ap.add_argument('--la', required=True, help='Basys 3 COM port (logic analyzer)')
    ap.add_argument('numbers', nargs='+', type=int, help='protocol numbers, e.g. 8 5 18')
    args = ap.parse_args()

    fixed = 'b.pulses(26, 0, [1])' in inspect.getsource(instrument.transaction)
    print(f'RMT start-up fix present in instrument.py: {fixed}\n')

    for n in args.numbers:
        t = build(n)
        sent = [tuple(x) for x in next(iter(t.lanes.values()))]
        with closing(Instrument(args.port)) as b, serial.Serial(args.la, 1000000, timeout=.45) as la:
            try:
                words, status, cap, warnings = transaction(b, t, la)
            finally:
                b.run(0)
        print(f'===== {n:02d} {CARDS[n][0]} =====')
        print(f'expected words : {[hex(w) for w in t.expected]}  ({decode(n, t.expected)})')
        print(f'returned words : {[hex(w) for w in words]}  ({decode(n, words)})   status {status:#04x}')
        for w in warnings:
            print(f'warning        : {w}')
        if not cap:
            print('no analyzer capture\n')
            continue
        rows, bad, tol = compare(sent, [tuple(x) for x in cap['lanes'][LANE]], cap['period'])
        print(f'analyzer       : {cap["period"]:.2f} us per sample, tolerance {tol:.1f} us, '
              f'{len(sent)} levels sent, {bad} differ')
        print('   #  level   sent (us)   seen (us)  note')
        shown = 0
        for k, lv, want, got, note in rows:
            if note or k < 4:
                g = '-' if got is None else f'{got:9.1f}'
                print(f'  {k:2d}    {lv}    {want:9.1f}   {g:>9}  {note}')
                shown += 1
            if shown > 14:
                print('  ...')
                break
        print()


if __name__ == '__main__':
    main()
