# Protocol lab: try the 20 survey protocols on the PIO engine

[17 December FPGA lab report](FPGA_Lab_2026-12-17.md) · [PDF for review](FPGA_Lab_2026-12-17.pdf)

**Interactive control panel.** Double-click [Start Workbench.cmd](Start%20Workbench.cmd) on Windows, or run `python3 -B dashboard/app.py` on Linux. The [workbench guide](dashboard/README.md) lists 10 interactive profiles, their test limits, serial wiring, waveform sources and exports. The original three card suites below remain available.

One environment for every protocol. Each protocol is **one card** (`lab/protocols/pNN_name.py`) that holds the
engine program, the settings, a device model, the ESP32 stimulus and **one checker used for both simulation
and hardware**. Results go to `RESULTS.md`. The plan for all 20 is in `PROTOCOL_PLAN.md`.

```
proto_lab/
├── PROTOCOL_PLAN.md          all 20: pins, pathways, real parts, expected problems, status
├── RESULTS.md                every run (SIM / ESP32 / REAL), written automatically
├── esp32/pio_bridge/         ONE ESP32 firmware for everything (host + device)
├── lab/
│   ├── run.py                laptop tool: list cards, run on hardware, live mode, terminal
│   ├── bridge.py             talks to the ESP32 bridge
│   ├── common.py             card format, loader, results log
│   ├── pio_asm.py            instruction encoder (copy of the main repo's)
│   └── protocols/            p10_nec.py, p12_quadrature.py, p13_ws2812.py, ...
└── sim/                      cocotb on the real engine RTL (../basys3_pio/rtl)
```

## Path 1: simulation (no hardware)

In WSL:
```bash
cd /mnt/c/Users/siddh/Desktop/asic/fpga/proto_lab/sim
make PROTO=p12_quadrature               # one card
make PROTO=p10_nec,p12_quadrature       # several
make                                    # all cards
```
Slow protocols run time-scaled (NEC at 1/20): the divider and the device timing shrink together, so the
program behaves the same in ticks.

## Path 2: FPGA + ESP32 playing the device

### One-time wiring (harness)

Keep the SPI wires. Add these, once, for all protocols. Use the 3V3 pin (pin 6) of any Pmod for pull-ups.

| ESP32 | Basys 3 | Engine pin | Used by |
|---|---|---|---|
| GPIO 5, 18, 23, 19, GND | JA pins 1, 2, 3, 4, 5 | SPI | always (host) |
| GPIO 26 | JXADC pin 1 | 15 (input) | IR, SENT, quadrature A, CAN RX |
| GPIO 27 | JXADC pin 2 | 16 (input) | quadrature B, HX711 DOUT, BiSS SLO, PDM |
| GPIO 34 | JC pin 1 | 8 (output) | WS2812, DALI TX, I2S BCLK, SD CLK |
| GPIO 35 | JC pin 2 | 9 (output) | clocks (HX711, BiSS, SHT, PDM), I2S WS |
| GPIO 32 | JC pin 3 | 10 (output) | I2S SD |
| GPIO 25 + 4.7k to 3V3 | JB pin 1 | 0 (open-drain) | 1-Wire, DHT22, UNI/O, CEC, SDA, SD CMD |
| GPIO 33 + 4.7k to 3V3 | JB pin 2 | 1 (open-drain) | SHT/I3C second line, SD DAT0 |

Remove the HC-SR04 and the UART-test wires first (they use JC pin 1/3 and JXADC pin 1/2 differently).
GPIO 34 and 35 are input-only on the ESP32: that is fine, they only listen.
All these pins are seen by the logic analyzer (`fpga\basys3_pio\tools\la_capture.py`, COM19).

### Steps

1. FPGA: the usual bitstream (`fpga\basys3_pio`, `source program.tcl`). No rebuild for any protocol.
2. ESP32: upload `esp32\pio_bridge\pio_bridge.ino` once (Arduino IDE, ESP32 Dev Module).
3. Laptop, in `lab\` (use the **ESP32's** COM port, not COM19):
   ```
   py run.py list                               # cards, pins, wiring
   py run.py hw p12_quadrature --port COM5      # run, check, log to RESULTS.md
   py run.py hw all --port COM5
   ```

### By hand, from a terminal

Arduino Serial Monitor (115200, "Newline") or `py run.py term --port COM5`. Type `help`. Example: load the
WS2812 program and send two pixels, then look at the result with the logic analyzer:
```
run 0
load 0 6021 F301 0027 F201 F300 00E0 0009 FF00 07E0 80A0
set 0 0 0001
set 0 1 0100
set 0 2 0601
set 0 3 0009
set 0 4 0009
push 0 00FF 00FF 0000
cap 34 200
run 1
capget 500
```
`capget` prints every level and its length in us, captured by the ESP32's RMT.

## Path 3: the real parts

Same engine pins as path 2; the part replaces the ESP32 on those wires (the ESP32 stays as the SPI host).
`py run.py list` prints the wiring for each part. Some cards have a live mode, for example
`py run.py live p12_quadrature --port COM5` prints the position while you turn a real encoder.

## Adding a protocol

Copy a card, change the program and the device model, add its cases and `check()`. Run it in simulation
until it passes, then on the board. Mark measured engine limits with `FINDING:` so they are logged without
failing the card.
