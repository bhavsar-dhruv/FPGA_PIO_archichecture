# PIO engine on the Basys 3, driven by an ESP32

The ESP32 plays the RP2350: it loads the UART program over SPI. The Basys 3 runs the real chip RTL
(`rtl/`, unchanged) inside a small FPGA wrapper.

## Folder

| File | What it is |
|---|---|
| `rtl/` | Copy of the chip RTL from `~/asic/PIO_architecture/src` |
| `copy_rtl.ps1` | Refreshes `rtl/` from WSL. Run it after every RTL change. |
| `basys3_pio_top.v` | FPGA wrapper: 100 to 50 MHz clock, reset, tri-state pins, LEDs |
| `basys3_pio.xdc` | Pin locations |
| `build.tcl` / `program.tcl` | Build the bitstream / load it on the board |
| `esp32/pio_host/pio_host.ino` | ESP32 sketch: link check, load, self-test, echo |
| `fpga_la.v` | Built-in logic analyzer: records 16 pins, sends them to the laptop over the board's USB |
| `tools/la_capture.py` | Laptop side of the logic analyzer: arms it, then writes `capture.html` (opens in the browser) and `capture.vcd` |
| `tools/la_view.py` | Draws the waveform page and decodes SPI and UART bytes |
| `sim/` | Simulation of the wrapper with the ESP32's exact steps, plus the logic analyzer (both pass) |

## Step 1: Wire it (power everything OFF first)

Each Pmod header has two rows of 6 pins. In the row marked **1**, pins 1–4 are signals, pin 5 is **GND** and
pin 6 is **3V3** (both printed on the board).

| ESP32 pin | Basys 3 | Signal |
|---|---|---|
| GPIO 5 | JA pin 1 | CS_n |
| GPIO 18 | JA pin 2 | SCK |
| GPIO 23 | JA pin 3 | MOSI |
| GPIO 19 | JA pin 4 | MISO |
| GND | JA pin 5 (GND) | ground |

Loopback jumper: **JC pin 1 → JXADC pin 1** (the engine's UART TX into its own UART RX).

Do **not** connect the ESP32's 3V3 or 5V pin to the Basys 3. Each board gets power from its own USB cable.

## Step 2: Build and program the FPGA

In Vivado's **Tcl Console**:

```tcl
cd C:/Users/siddh/Desktop/asic/fpga/basys3_pio
source build.tcl
source program.tcl
```

`build.tcl` prints `Worst setup slack (WNS)`. It must be 0 or more, or the script stops.

## Step 3: Program the ESP32

1. Arduino IDE 2 → Boards Manager → install **esp32 by Espressif Systems**.
2. Open `esp32/pio_host/pio_host.ino`.
3. Tools → Board → **ESP32 Dev Module**. Tools → Port → the ESP32's COM port.
4. Upload. (If it waits at "Connecting...", hold the ESP32's **BOOT** button until it starts.)
5. Tools → **Serial Monitor**, 115200 baud. Press the ESP32's **EN** (reset) button.

## Step 4: What you should see

```
=== PIO engine host (ESP32) ===
Status before: 0x00
Status after 4 pushes to SM1: 0x04
SPI link: OK (both directions)
Self-test RX 0: 0x0050
Self-test RX 1: 0x0049
Self-test RX 2: 0x004F
Self-test RX 3: 0x0021
Self-test: PASS (4/4 bytes)
```

Then type text and press Enter. Each character comes back as `RX: 0x.. 'c'`.
On the board, LED 7 flickers while the ESP32 talks, and LED 0 flickers as UART TX sends.

## If it fails

| Message | Likely cause |
|---|---|
| `SPI link: FAILED`, status `0x00` or `0xFF` | Wiring of JA, missing GND, FPGA not programmed, or wrong ESP32 pins (ESP32-S3/C3 differ) |
| Link OK, self-test FAIL with 0 bytes | Loopback jumper missing or on the wrong pins |
| Link OK, self-test bytes wrong | Tell Claude the exact values printed |

Press **btnC** (centre button) to reset the engine, then **EN** on the ESP32 to run everything again.

## See the waveforms (built-in logic analyzer)

Vivado's ILA needs a paid licence tier, so the FPGA has its own small analyzer (`fpga_la.v`). It records
16 signals at up to 50 MHz and sends them over the Basys 3's own USB cable.

| Channel | Signal | Channel | Signal |
|---|---|---|---|
| 0 | `cs_n` | 4 | `uart_tx_pin8` (JC pin 1) |
| 1 | `sck` | 5–7 | `pin9`–`pin11` (JC pins 2–4) |
| 2 | `mosi` | 8 | `uart_rx_pin15` (JXADC pin 1) |
| 3 | `miso` | 9 | `pin16` (JXADC pin 2) |
| | | 10–15 | `pin0`–`pin5` (JB) |

1. Find the Basys 3's serial port: Device Manager → Ports (COM & LPT) → "USB Serial Port (COMx)".
   (The ESP32 has its own, different COM port.) pyserial is already installed.
2. Arm it:
   ```
   cd C:\Users\siddh\Desktop\asic\fpga\basys3_pio\tools
   py la_capture.py --port COM7 --div 4
   ```
   LED 15 lights: it waits for the trigger (default: CS_n falls).
3. Press **EN** on the ESP32 (or type a letter in the Serial Monitor). LED 14 flickers while the recording is sent.
4. **`capture.html` opens in your browser**: the waveforms, with SPI and UART bytes decoded.
   Mouse wheel = zoom, drag = move, double-click = see everything.

Other viewer (already installed in WSL): `wsl gtkwave /mnt/c/Users/siddh/Desktop/asic/fpga/basys3_pio/tools/capture.vcd`

Useful settings:

| Command | Records |
|---|---|
| `py la_capture.py --port COM7 --div 4` | 819 us at 100 ns per sample: a few SPI commands |
| `py la_capture.py --port COM7 --trigger uart_tx --div 9` | 1.6 ms at 200 ns per sample: up to about 18 UART characters (87 us each) |
| `py la_capture.py --port COM7 --now --div 49` | 8 ms at 1 us per sample, starting at once |

The first 1/8 of each recording is from before the trigger.
