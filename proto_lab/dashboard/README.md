# PIO Workbench

[17 December FPGA test report and next ten experiments](../FPGA_Lab_2026-12-17.md) · [PDF](../FPGA_Lab_2026-12-17.pdf)

Run one user-defined transaction through a two-machine Basys 3 PIO engine. Choose a simulated device in Icarus or an ESP32 on a physical bench. The panel starts in RTL mode and runs one NEC example. No physical device is opened until you choose hardware mode and run a test.

![Workbench with a simulated NEC read](workbench.png)

## Start

- Windows on this workstation — double-click **Start Workbench.cmd** in the parent folder. Alternatively, from the FPGA repository run `python -B proto_lab/dashboard/app.py`. Use Windows Python for Windows COM ports.
- Linux — run `python3 -B proto_lab/dashboard/app.py`. Linux hardware mode requires the serial devices to be visible in Linux.
- Use Python 3.10 or newer and install pyserial with `python -m pip install pyserial` for hardware. RTL mode needs Bash and Icarus Verilog with vvp in PATH or ~/ttsetup/bin. Windows uses the default WSL distro for RTL. The repository includes all six Verilog sources.
- The server listens on [127.0.0.1:8765](http://127.0.0.1:8765/). If that port is occupied use `--port 8766`. Ctrl+C stops it. No network service or third-party front-end assets are needed.

## Bench setup

1. Use the Basys 3 image [basys3_pio.bit](../../basys3_pio/out/basys3_pio.bit) and flash [pio_bridge.ino](../esp32/pio_bridge/pio_bridge.ino) to an ESP32 Dev Module using a compatible Arduino-ESP32 3.x toolchain. Close Arduino Serial Monitor, other port viewers and the standalone logic analyzer.
2. Use the [protocol harness](../README.md). Disconnect older ultrasonic and UART test wires. Use 3.3 V logic and a common ground. Disconnect other devices driving these inputs before running the ESP32 stimulus.
3. Select **ESP32 + FPGA**, refresh ports, select a bench and assign its ESP32 COM port. Optionally select the separate Basys USB-UART COM port. The browser stores three independent sets of port choices. Transactions run one bench at a time. USB opening may reset the ESP32. A successful bridge ping checks firmware identity only.
4. Start with quadrature at three cycles. Expect +12, with the invalid-transition IRQ clear. Try −3 and expect −12 on a new run. Every transaction runs the repository cleanup and replaces the current FPGA program. The panel stops both SMs afterward. Stopping alone does not clear queued data or release all pins.

| ESP32 | Basys 3 | Function |
|---|---|---|
| 5, 18, 23, 19 | JA1, JA2, JA3, JA4 | CS, SCK, MOSI, MISO |
| GND | JA5 | Common reference |
| 26 | JXADC1 | P15 logic stimulus or quadrature A |
| 27 | JXADC2 | P16 quadrature B |
| 34 | JC1 | P8 WS2812B measurement |

The DHT22, CEC and CAN tests here deliberately use isolated logic-level waveform injection on P15. Their final physical interfaces in the survey plan have different wiring. Do not connect an HDMI connector, a powered lighting bus or a vehicle bus to this harness.

## Execution path

Browser → local Python → USB serial at 115200 baud → ESP32 SPI controller at 1 MHz → PIO engine. The same ESP32 generates the selected test signal via RMT or the simultaneous A/B GPIO command. SM0 processes input and pushes 16-bit words. The bridge polls status, reads SPI command 05 and returns USB text to Python. The UI displays the received words before interpreting fields. For LEDs the FPGA drives the waveform and an ESP32 RMT receiver measures the output. There is no sensor reply or RX FIFO read for that case.

**Run test** uses your settings. **Test all 10** uses the ten default transactions on one bench. **Run card suite** in hardware mode invokes the original fixed NEC, quadrature or LED checker, including negative and stress cases. It returns a log instead of a single trace. **Run history** keeps the latest 80 results in this tab and shows the original RESULTS.md separately. Download JSON before closing the tab. The dashboard does not append custom runs to the team's results log.

| # | Test | What a passing transaction establishes |
|---|---|---|
| 03 | SENT | Two words of eight nibbles match, assuming 3 µs ticks and 9 µs low pulses. Enter the CRC nibble yourself. No sync calibration or CRC check. |
| 04 | DHT22 | Sensor reply with humidity, signed temperature and checksum decoded. Host request, sensor reaction and pull-up behavior excluded. |
| 05 | DALI | Fixed 16-bit forward frame decoded with a known start phase. No backward reply. |
| 08 | RC5 | Classic Manchester frame decoded, fixed toggle zero. |
| 09 | SIRC | One 12-bit Sony envelope decoded. |
| 10 | NEC | Address, command and both complements match. The early hardware mismatch (`CB34` read as `CA34`) was an SPI read-back bug, fixed in `spi_host.v` on 17 Dec 2026; the card suite now passes on the board. |
| 12 | Quadrature | Final signed count and IRQ checked after reading past buffered positions. |
| 13 | WS2812B | Two preloaded pixels decoded and checked with the repository timing windows. Run the legacy suite for streaming gaps. |
| 14 | CEC | Samples a single polling header, EOM and an injected ACK. No address arbitration or actual ACK drive. |
| 18 | Classical CAN | Compares 64 sampled bits with a generated standard 11-bit ID, one-byte data frame including CRC, stuffing, modeled ACK and idle. No resynchronization, arbitration or live CAN controller. |

The other ten entries show the existing feasibility plan. They require separate programs, device logic or wiring. The pass indicator covers the current vector only. The seven added probes use the stock firmware and are separate from the three legacy regression cards.

**RMT start-up pulse (fixed 17 Dec 2026).** When the ESP32 starts its RMT on GPIO 26 it drives the pin low for
about 1.1 ms (measured with `lab/diag_nec.py`). The first version reset GPIO 26 to a plain GPIO before every
transaction, so that pulse landed at the start of each frame. NEC, SIRC, DHT22, SENT and CEC re-synchronise on
later edges and did not notice; RC5, DALI and CAN time every bit from the first falling edge and failed on the
board. Adding the same 1.1 ms to the RTL stimulus reproduces exactly those three failures. Each transaction now
starts the RMT (1 µs pulse, line left high) before the program is loaded; `test_rmt_started_before_program_load`
checks that order.

## Waveforms and evidence

- **RTL test stimulus** and **Commanded stimulus** show requested timings on the original time axis. They are not samples. In accelerated RTL runs slow dividers and stimuli shrink together. Quadrature uses 4 µs per simulated step. SPI stays at 1 MHz. Inspect scale under the program details. Board timing still needs verification.
- **RTL SPI readback** shows simulated CS, SCK, MOSI and MISO from the actual Verilog readback phase. The bench reads MISO 100 ns after each SCK rising edge, like the real ESP32. An ideal read before the edge hid the MISO hold-time bug: with the pre-fix `spi_host.v` this bench fails 6 of the 10 profiles; with the fixed RTL all pass. **RTL pin output** is the simulated LED signal. **ESP32 RMT capture** shows returned LED durations at 0.1 µs resolution.
- **Basys 3 capture** is a separate physical measurement. It records 8192 samples including 1024 before the trigger, at 20 ns to 5.12 µs intervals. Long frames such as NEC exceed its maximum 36.7 ms post-trigger window. A clipped capture can coexist with a complete RX result. SPI can alias when sampled slowly. If a trigger is missed, reset the FPGA analyzer before retrying.
- Zoom, pan and click twice to measure elapsed time. VCD exports the displayed source's full time range in ns. JSON includes returned data and, when present, all 16 analyzer channels as packed sample words in the order defined by [la_capture.py](../../basys3_pio/tools/la_capture.py).

## Reproduce the checks

From this directory run `python -B -m unittest -v`. The tests cover 21 nominal and boundary transactions through the RTL, invalid settings, missing data and a simulated analyzer link. The on-board electrical path and peripheral interoperability must be verified separately. To add another profile, define its input fields, build a Trial, specify the expected words and decoder, and test the hardware transport before marking it supported.
