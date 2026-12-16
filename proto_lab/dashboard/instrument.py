"""Hardware transactions. An ESP32 and (optionally) one Basys analyzer per bench."""
import sys
import time
from contextlib import closing
from profiles import ROOT, decode, nec, quad, ws
from bridge import Bridge
from common import hw_load, bits_to_words

sys.path.insert(0, str(ROOT.parent / 'basys3_pio' / 'tools'))
from la_capture import CHANNELS, config_bytes, parse_dump


class Instrument(Bridge):
    def _wait_ready(self, seconds=4):
        try:
            super()._wait_ready(seconds)
            if self.cmd('ping') != ['pio_bridge 1']:
                raise RuntimeError('Expected pio_bridge 1. Check the ESP32 port and sketch.')
            self.ser.timeout = .012
        except BaseException:
            self.close()
            raise


def segments(samples, channel, period):
    out = []
    for sample in samples:
        v = sample >> channel & 1
        if out and v == out[-1][0]:
            out[-1][1] += 1
        else:
            out.append([v, 1])
    return [[v, round(length*period, 4)] for v, length in out]


def arm(la, t):
    if t.number == 12:
        channel = 9 if t.states[0] == '2' else 8
    else:
        channel = 4 if t.number == 13 else 8
    total = sum(d for _, d in next(iter(t.lanes.values()))) if t.lanes else 70
    div = min(255, int(total / (7167*.02)))
    period = (div+1)*.02
    la.reset_input_buffer()
    la.write(config_bytes(channel, t.number in (12, 13), False, div))
    time.sleep(.025)
    return period, total > 7167*period


def transaction(b, t, analyzer=None):
    n = t.number
    if n == 12:
        b.quad('0', 100)
    elif n != 13:
        # Hand GPIO 26 to the RMT now, BEFORE the program is loaded: 1 us low, then the line idles high.
        # Starting the RMT drives the pin low for ~1.1 ms (measured with diag_nec.py). Doing that here,
        # instead of inside the frame's own pulses command, keeps it out of the frame. Receivers that time
        # every bit from the first falling edge (RC5, DALI, CAN) failed on the board because of it.
        b.pulses(26, 0, [1])
    hw_load(b, t.prog)
    # Give slow programs time to reach their idle WAIT after run.
    time.sleep(.015)
    if n == 13:
        b.cap_arm(34, 200)
    if analyzer:
        period, clipped = arm(analyzer, t)
    if n == 13:
        b.run(1)
        t.lanes = {'DIN · P8': b.cap_get(500)}
        words = []
    elif n == 12:
        b.quad(t.states, t.step)
        words = b.read(0, 6, 100)
    else:
        b.pulses(26, 0, [d for _, d in next(iter(t.lanes.values()))])
        words = b.read(0, len(t.expected), 200)
    status = b.status()
    capture, warnings = None, []
    if analyzer:
        try:
            samples = parse_dump(analyzer.read, 2)
            if len(samples) != 8192:
                raise ValueError('Unexpected FPGA analyzer depth')
            names = CHANNELS.copy()
            names[4], names[8], names[9] = 'DIN · P8', 'A · P15' if n == 12 else 'DATA · P15', 'B · P16'
            channels = ([8, 9] if n == 12 else [4] if n == 13 else [8]) + [0, 1, 2, 3]
            capture = dict(period=period, trigger=round(period*1024, 4),
                           lanes={names[i]:segments(samples,i,period) for i in channels},
                           samples=samples)
            if clipped:
                warnings.append('The 8192-sample analyzer window covers only the start of this frame.')
        except (TimeoutError, IndexError, ValueError, OSError) as e:
            warnings.append(f'Analyzer unavailable ({e}). Check the Basys port, reset the analyzer and retry.')
    return words, status, capture, warnings


def hardware(t, port, la_port):
    import serial
    with closing(Instrument(port)) as b:
        try:
            if la_port:
                with serial.Serial(la_port, 1000000, timeout=.45) as analyzer:
                    return transaction(b, t, analyzer)
            return transaction(b, t)
        finally:
            b.run(0)


def regression(n, port):
    card = {10:nec, 12:quad, 13:ws}[n]
    log = []
    with closing(Instrument(port)) as b:
        try:
            observations = card.hw(b, log.append)
            issues = card.check(observations)
        finally:
            b.run(0)
    fail = any(not p.startswith('FINDING') for p in issues)
    return dict(result='Fail' if fail else 'Finding' if issues else 'Pass',
                decoded='Original card suite', log=log, issues=issues,
                observations=observations, n=n, mode='Board suite', source='Suite log')


def measure(t, port='', la=''):
    n = t.number
    capture, warnings, scale, spi = None, [], 1, None
    if port:
        words, status, capture, warnings = hardware(t, port, la)
    else:
        from simulate import simulate
        words, status, scale, spi = simulate(t)
    issues = []
    seen = words[:]
    source = 'Commanded stimulus'
    if n == 13:
        source = 'ESP32 RMT capture' if port else 'RTL pin output'
        seg = next(iter(t.lanes.values()))
        issues, bits, _ = ws.analyse(seg, t.bits)
        if len(bits) != len(t.bits):
            issues.append(f'Expected 48 pulses, captured {len(bits)}')
        if not seg:
            issues.append('No pulses received')
        seen = bits_to_words(bits[:len(bits)//16*16])
    elif n == 12:
        if len(words) < 5:
            issues.append('Not enough samples for a fresh position')
        if status & 16:
            issues.append('Invalid transition flag set')
        seen = words[-1:]
    elif not port:
        source = 'RTL test stimulus'
    if seen != t.expected:
        issues.append('Returned data differs from the requested frame' if seen else 'No complete data returned')
    return dict(n=n, mode='Hardware' if port else 'RTL', result='Fail' if issues else 'Pass',
                issues=issues, warnings=warnings, source=source, lanes=t.lanes, capture=capture, spi=spi,
                expected=t.expected, actual=seen, words=words, status=status,
                decoded=decode(n, seen), scale=scale, program=t.prog.words, settings=t.prog.settings)
