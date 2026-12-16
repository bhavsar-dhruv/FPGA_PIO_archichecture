"""Build an interactive transaction, shared by the simulator and USB bridge."""
import sys
from pathlib import Path
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lab'))
from common import Program, signed16, bits_to_words
from protocols import p10_nec as nec, p12_quadrature as quad, p13_ws2812 as ws
from pio_asm import wait, jmp, set_, mov, in_, push, pin_bases, execctrl, wrap


def field(label, value, low=0, high=255):
    return dict(label=label, value=value, low=low, high=high)


# For receive-only probes, the ESP32 injects a logic-level envelope on pin 15.
CARDS = {
    10: ('NEC infrared', 'Remote control', 'Demodulated envelope • 32 bits',
         [field('Address', '34'), field('Command', 'A2')]),
    12: ('Quadrature A/B', 'Encoder', 'Two inputs • signed position and invalid-step IRQ',
         [field('Cycles (+ / −)', 3, -32, 32), field('Step (µs)', 200, 10, 2000)]),
    13: ('WS2812B', 'LED output', 'Two RGB pixels • FPGA transmits, ESP32 measures',
         [field('Pixel 1', '#ff4400'), field('Pixel 2', '#00df88')]),
    9: ('Sony SIRC', 'Remote control', '12-bit envelope • one frame',
        [field('Device', 5, 0, 31), field('Command', 21, 0, 127)]),
    8: ('Philips RC5', 'Remote control', '14-bit Manchester envelope • fixed toggle 0',
        [field('Device', 5, 0, 31), field('Command', 12, 0, 63)]),
    4: ('DHT22', 'Sensor response', 'Response only • no open-drain request or handshake from FPGA',
        [field('Humidity (0.1% RH)', 555, 0, 1000), field('Temp. (0.1 °C)', 246, -400, 800)]),
    3: ('SENT', 'Hall sensor', '3 µs fixed tick • eight raw nibbles, no CRC validation',
        [field('Status + data (hex)', '0123', 0, 65535), field('Data + CRC (hex)', '4567', 0, 65535)]),
    5: ('DALI', 'Lighting', '16-bit forward frame • logic level only, no reply',
        [field('Address byte', '06'), field('Data byte', '80')]),
    14: ('HDMI-CEC', 'Device control', 'Passive poll capture • injected ACK, no physical HDMI bus',
         [field('Initiator', 4, 0, 14), field('Destination', 0, 0, 14)]),
    18: ('Classical CAN', 'Passive capture', '100 kbit/s • one byte, simulated bus, no arbitration or resync',
         [field('11-bit ID', '123', 0, 2047), field('Payload', 'A5')]),
}
PENDING = {1:'HX711', 2:'1-Wire', 6:'UNI/O', 7:'BiSS C', 11:'SHT1x',
           15:'I²S', 16:'PDM', 17:'I3C', 19:'Native SD', 20:'Camera bus'}


def parse(f, value):
    import re
    default = f['value']
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ValueError(f['label'])
        if default.startswith('#'):
            if re.fullmatch('#[0-9a-fA-F]{6}', value):
                return int(value[1:], 16)
            raise ValueError('Choose an RGB color')
        if not re.fullmatch('[0-9a-fA-F]{1,%d}' % len(default), value):
            raise ValueError('Invalid hex value for ' + f['label'])
        value = int(value, 16)
    if type(value) is not int or not f['low'] <= value <= f['high']:
        raise ValueError('Out of range: ' + f['label'])
    return value


def rx(code, divider, right=False):
    return Program(code, [(0, 0, divider), (0, 1, pin_bases(in_base=15)),
                          (0, 2, execctrl(jmp_pin=15, in_shr=int(right))),
                          (0, 3, wrap(0, len(code)-1)), (0, 4, 0)])


def edge(level, delay=0):
    return wait(level, 'pin', 0, d=delay)


def manchester(word, width, half_us, inverted):
    # Index time from the first falling edge. Sample one half-bit per bit
    # around its centre. RC5 idle merges with the first space.
    levels = []
    for i in reversed(range(width)):
        v = ((word >> i) & 1) ^ inverted
        levels.extend([1-v, v])
    durations = []
    previous = 1
    for level in levels:
        if level != previous:
            durations.append(half_us)
        elif durations:
            durations[-1] += half_us
        previous = level
    # RMT returns high at end of an odd-length train.
    if len(durations) % 2 == 0:
        durations.pop()
    # 10 ticks per half. RC5 samples second half 5 ticks after first
    # falling edge, DALI samples first data bit's second half at tick 35.
    code = ([mov('isr', 'null', '~')] if inverted else []) + [set_('x', width-1), edge(1), edge(0, 4)]
    if not inverted:
        code += [jmp(4, d=29)]
    loop = len(code)
    code += [in_('pins', 1), jmp(loop, 'x--', d=18)]
    if inverted:
        code += [mov('isr', 'isr', '~')]
    # Stop after one frame: jump to this same instruction. (It used to jump one address past the end of
    # the program. In RTL that word is 0x0000 = JMP 0, but on the board program memory is never cleared,
    # so it ran leftover instructions from the previous program.)
    code += [push()]
    code += [jmp(len(code))]
    return rx(code, round(half_us*5)), durations


def sent_program():
    # Tick 1 us. Measure the duration of the high phase.
    # High lasts 27 + 3*n us. Count HIGH at 28,31,... us to obtain n.
    return rx([edge(1), edge(0), edge(1), set_('y', 3),  # sync
               edge(0), edge(1, 26), mov('x', 'null', '~'),
               jmp(9, 'pin'), jmp(10), jmp(7, 'x--', d=1),
               mov('x', 'x', '~'), in_('x', 4), jmp(5, 'y--'),
               push(), set_('y', 3), jmp(5)], 50)


def can_frame(identifier, payload):
    # Base data frame, DLC=1. Compute CRC before bit stuffing.
    data = f'0{identifier:011b}0000001{payload:08b}'
    crc = 0
    for value in data:
        feedback = (crc >> 14) ^ int(value)
        crc = ((crc << 1) & 0x7fff) ^ (0x4599 if feedback else 0)
    stream = ''
    for value in data + f'{crc:015b}':
        stream += value
        if stream.endswith(value*5):
            stream += str(1-int(value))
    # CRC delimiter, modelled dominant ACK, delimiter, EOF and recessive idle.
    stream = (stream + '10').ljust(64, '1')
    durations = []
    for value in stream:
        if int(value) == len(durations) % 2:
            durations.append(10)
        else:
            durations[-1] += 10
    return bits_to_words(list(map(int, stream))), durations[:-1]


@dataclass
class Trial:
    number: int
    prog: Program
    expected: list
    lanes: dict
    bits: list = None
    states: str = ''
    step: int = 0


def build(n, args=None):
    fields = CARDS[n][3]
    if args is None:
        args = [f['value'] for f in fields]
    if not isinstance(args, list) or len(args) != 2:
        raise ValueError('Two input values required')
    a, b = [parse(f, v) for f, v in zip(fields, args)]
    if n == 12:
        if not a:
            raise ValueError('Choose at least one cycle')
        states = ('2310' if a > 0 else '1320') * abs(a)
        lanes = {name: [(int(c) >> i & 1, b) for c in '0'+states]
                 for i, name in enumerate(['A · P15', 'B · P16'])}
        return Trial(n, quad.build(), [(4*a) & 65535], lanes, states=states, step=b)
    if n == 13:
        words, bits = ws.pixels_to_words([((p >> 8)&255, p >> 16, p&255) for p in (a, b)])
        prog = ws.build()
        prog.preload = [(0, words)]
        prog.run_mask = 0
        return Trial(n, prog, words, {}, bits=bits)
    if n == 10:
        prog, durations = nec.build(), nec.frame(a, b)
        want = [a | ((255-a)<<8), b | ((255-b)<<8)]
    if n == 9:
        value = (a << 7) | b
        durations = [2400, 600]
        for i in range(12):
            durations.extend([1200 if value >> i & 1 else 600, 600])
        durations.pop()
        # Sample after 900 us and invert the active-low marks.
        prog = rx([set_('x', 11), edge(1), edge(0), edge(1), edge(0, 14),
                   in_('pins', 1), edge(1), jmp(4, 'x--'),
                   mov('isr', 'isr', '~'), in_('null', 4), push(), jmp(11)], 3000, True)
        want = [value]
    if n == 8:
        value = 0x3000 | a << 6 | b
        prog, durations = manchester(value, 14, 889, True)
        want = [value]
    if n == 5:
        value = a << 8 | b
        prog, durations = manchester(0x10000 | value, 17, 416.7, False)
        # The start bit provides the phase reference, so collect 16 data bits.
        prog.words[0] = set_('x', 15)
        want = [value]
    if n == 4:
        temp = abs(b) | (0x8000 if b < 0 else 0)
        crc = ((a >> 8) + a + (temp >> 8) + temp) & 255
        want = [a, temp, crc]
        durations = [80, 80]
        for word, width in zip(want, (16, 16, 8)):
            for i in reversed(range(width)):
                durations.extend([50, 70 if (word >> i)&1 else 27])
        durations.append(50)
        code = [edge(1), edge(0), edge(1)]
        for width in (16, 16, 8):
            loop = len(code)+1
            code += [set_('x', width-1), edge(0), edge(1, 19),
                     in_('pins', 1), jmp(loop, 'x--'), push()]
        prog = rx(code + [jmp(len(code))], 100)
    if n == 3:
        prog, want = sent_program(), [a, b]
        durations = [9, 159]
        for x in f'{a:04X}{b:04X}':
            durations.extend([9, 27+3*int(x, 16)])
        durations.append(9)
    if n == 14:
        value = ((a << 4 | b) << 2) | 2
        durations = [3700, 800]
        for i in reversed(range(10)):
            low = 600 if value >> i & 1 else 1500
            durations.extend([low, 2400-low])
        durations.pop()
        prog = rx([set_('x', 9), edge(1), edge(0), edge(1), edge(0, 20),
                   in_('pins', 1), edge(1), jmp(4, 'x--'), push(), jmp(9)], 2500)
        want = [value]
    if n == 18:
        want, durations = can_frame(a, b)
        # Sample at bit centre. Both loop paths take ten 1 us ticks.
        prog = rx([set_('x', 15), edge(1), edge(0, 4), in_('pins', 1),
                   jmp(8, 'x--'), push(), set_('x', 15), jmp(3, d=5),
                   jmp(3, d=7)], 50)
    return Trial(n, prog, want, {'DATA · P15': [(i % 2, d) for i, d in enumerate(durations)]})


def decode(n, words):
    if not words:
        return 'No data'
    a, *rest = words
    b = rest[0] if rest else 0
    if n == 12:
        return f'Position {signed16(words[-1]):+d}'
    if n == 10 and len(words) == 2:
        addr, cmd, ok = nec.decode(a, b)
        return f'Address {addr:02X} · Command {cmd:02X} · ' + ('complements OK' if ok else 'bad complement')
    if n == 4 and len(words) == 3:
        valid = ((a >> 8) + a + (b >> 8) + b) & 255 == words[2]
        return f'{a/10:.1f}% RH · {(-1 if b & 32768 else 1)*(b&32767)/10:.1f} °C · ' + ('checksum OK' if valid else 'bad checksum')
    if n in (8, 9):
        k = 6 if n == 8 else 7
        return f'Device {(a >> k)&31} · Command {a & ((1<<k)-1)}'
    if n == 5:
        return f'Address {a>>8:02X} · Data {a&255:02X}'
    if n == 14:
        return f'{a>>6} → {(a>>2)&15} · EOM {(a>>1)&1} · ACK {a&1}'
    if n == 18 and len(words) == 4:
        unstuffed, run = '', ''
        for bit in ''.join(f'{v:016b}' for v in words):
            if len(run) < 5:
                unstuffed += bit
            elif bit == run[0]:
                return 'Invalid bit stuffing'
            run = run+bit if run.startswith(bit) else bit
            if len(unstuffed) == 27:
                return f'ID {int(unstuffed[1:12],2):03X} · Data {int(unstuffed[19:],2):02X}'
    if n == 13 and len(words) == 3:
        return 'RGB ' + ' / '.join(f'#{x[2:4]}{x[:2]}{x[4:]}' for x in
                                  (f'{a:04X}{b>>8:02X}', f'{b&255:02X}{words[2]:04X}'))
    return 'Raw ' + ' '.join(f'{x:04X}' for x in words)
