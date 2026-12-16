"""Run Icarus locally, or in WSL when the dashboard owns Windows COM ports."""
import os
import subprocess
from pathlib import Path
from profiles import CARDS, build

HERE = Path(__file__).resolve().parent



def simulate(t):
    p = t.prog
    commands = []

    def xfer(data):
        commands.append(f'{len(data)} {bytes(data).hex()}')

    def drive(value, us):
        commands.append(f'{-round(us * 1000 / scale)} {value}')

    # Compress long input frames and the receiver divider together. Display
    # stimulus on the original time axis. Keep SPI at 1 MHz, and LED timing exact.
    div = p.settings[0][2]
    short = min(div, 10) if t.number != 3 else div
    scale = div / short
    if t.number == 12:
        scale = t.step / 4
    idle = 0 if t.number == 12 else 1
    drive(idle, 2)
    for i, w in enumerate(p.words):
        xfer([1, i, w>>8, w&255])
    for sm, sel, v in p.settings:
        if sel == 0:
            v = short
        xfer([2, sm, sel, v>>8, v&255])
    for sm, words in p.preload:
        for w in words:
            xfer([4, sm, w>>8, w&255])
    xfer([3, 1])
    drive(idle, max(20, div / 5))
    if t.number == 12:
        for c in t.states:
            drive(c, t.step)
    elif t.number != 13:
        for level, duration in next(iter(t.lanes.values())):
            drive(level, duration)
    drive(idle, 90 * scale)
    xfer([6, 0])
    for _ in range(6 if t.number == 12 else 0 if t.number == 13 else len(t.expected)):
        xfer([6, 0])
        xfer([5, 0, 0, 0])
    xfer([6, 0])
    cmd = ['bash', 'simulate.sh']
    if os.name == 'nt':
        cmd = ['wsl.exe', '--cd', str(HERE), '--'] + cmd
    run = subprocess.run(cmd, input=('\n'.join(commands)+'\n').encode(), cwd=HERE,
                         capture_output=True, timeout=35)
    lines = run.stdout.decode(errors='replace').splitlines()
    if run.returncode or not any(x.startswith('done ') for x in lines):
        raise RuntimeError('Icarus simulation failed. Check WSL and iverilog. ' +
                           run.stderr.decode(errors='replace')[-400:])
    status, words, edges, bus = [], [], [], {}
    for line in lines:
        parts = line.split()
        if line.startswith('word '):
            words.append(int(parts[1], 16))
        elif line.startswith('status '):
            status.append(int(parts[1], 16))
        elif line.startswith('edge '):
            edges.append((int(parts[1]), int(parts[2])))
        elif line.startswith('spi '):
            bus[int(parts[1])] = parts[2]
        elif line.startswith('done '):
            end = int(parts[1])
    if t.number == 13:
        edges.append((end, 0))
        t.lanes = {'DIN · P8': [(v, (b-a)/1000) for (a,v),(b,_) in zip(edges,edges[1:])]}
    words = [w for w, st in zip(words, status[1:-1]) if st & 2]
    spi = {}
    for i, name in enumerate(['CS_n', 'SCK', 'MOSI', 'MISO']):
        lane = []
        for (a, levels), b in zip(bus.items(), list(bus)[1:] + [end]):
            v = int(levels[i])
            if lane and lane[-1][0] == v:
                lane[-1][1] += b-a
            else:
                lane.append([v, b-a])
        spi[name] = [(v, ns/1000) for v, ns in lane]
    return words, status[-1], scale, spi


if __name__ == '__main__':
    for n in CARDS:
        t = build(n)
        print(n, simulate(t)[:3], t.expected, flush=True)
