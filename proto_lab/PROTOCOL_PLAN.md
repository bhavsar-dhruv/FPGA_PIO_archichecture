# Protocol lab plan: the 20 survey protocols on the PIO engine

Source: `Desktop\asic\PIO_Industry_Protocol_Survey.md` (16 Dec 2026). Plan written 17 Dec 2026.
Every row uses the **same FPGA bitstream** and the **same harness wiring** (see README). No RTL change during
the survey: every failure is logged as a finding.

## The three pathways

| Path | Who plays the device | What it proves | Cost |
|---|---|---|---|
| **1 SIM** | A Python model in cocotb, on the real engine RTL | The program logic, timing in ticks, edge cases | Free, every protocol, run first |
| **2 ESP32** | The ESP32's hardware-timed peripherals (RMT, I2S, TWAI, GPIO) on the harness wires | Real pins, real clocks, real host (SPI) timing | Free, wiring already done |
| **3 REAL** | The actual part (sensor, LED, remote, card) | Interoperability with a real device | A few cheap modules |

## Status of the 20

| # | Protocol | Engine pins | SIM (path 1) | ESP32 (path 2) | REAL part (path 3, 3.3 V safe) | Status |
|---|---|---|---|---|---|---|
| 01 | HX711 | 9 PD_SCK out, 16 DOUT in | planned | slow clock only (ESP32 reacts in a few us) | HX711 module, VCC 3.3 V | next |
| 02 | 1-Wire (DS18B20) | 0 DQ (open-drain) | planned | no (presence reply needs < 15 us reaction) | DS18B20 + 4.7k pull-up | next |
| 03 | SENT | 15 in | planned | yes (RMT makes the frames) | TLE4998S is hard to buy | next |
| 04 | DHT22 | 0 DATA (open-drain) | planned | yes (ms reaction, RMT reply) | DHT22 / AM2302, 10k pull-up | next |
| 05 | DALI | 8 TX, 15 RX (logic level) | planned | yes (RMT capture + reply) | Needs a DALI bus supply: skip | planned |
| 06 | UNI/O | 0 SCIO (open-drain) | planned | no (fast turnaround) | 11AA010 in TO-92 | planned |
| 07 | BiSS C | 9 MA out, 16 SLO in | planned | slow clock only | Encoders are expensive: skip | planned |
| 08 | RC5 IR | 15 in | planned | yes (RMT envelope) | 36 kHz receiver + Philips remote | planned |
| 09 | SIRC IR | 15 in | planned | yes (RMT envelope) | 40 kHz receiver + Sony remote | planned |
| 10 | NEC IR | 15 in | **PASS + finding** | ready to run | VS1838B receiver + any NEC remote | **built** |
| 11 | SHT1x | 9 SCK out, 0 DATA (open-drain) | planned | slow clock only | Obsolete part: SIM/ESP32 only | planned |
| 12 | Quadrature | 15 A, 16 B | **PASS** | ready to run | KY-040 encoder at 3.3 V | **built** |
| 13 | WS2812B | 8 DIN | **PASS + finding** | ready to run (RMT capture) | WS2812B pixels (+ 74AHCT125) | **built** |
| 14 | HDMI-CEC | 0 CEC (open-drain) | planned | yes (ms timing) | Real TVs: skip (risk) | planned |
| 15 | I2S | 8 BCLK, 9 WS, 10 SD | planned | yes (ESP32 I2S slave captures) | MAX98357A amplifier | planned |
| 16 | PDM | 9 CLK out, 16 DATA in | planned | no (a mic must follow our clock) | MP34DT01/06 breakout | planned |
| 17 | I3C | 0 SDA, 1 SCL | planned | no (ESP32 has no I3C) | LSM6DSV16X breakout (later) | planned |
| 18 | Classical CAN | 15 RX, 8 TX | planned | yes (ESP32 TWAI, passive receive first) | 2 x SN65HVD230 (not TJA1050: 5 V) | planned |
| 19 | SD (native) | 8 CLK, 0 CMD, 1 DAT0 | planned (card model) | no | microSD breakout **without** 5 V regulator/shifter | planned |
| 20 | Parallel camera | 0-7 D, 15 PCLK, 16 HREF, 17 VSYNC | planned (slow model) | yes (slow fake camera, 11 GPIO) | OV7670 (XCLK from ESP32 LEDC, setup by ESP32) | planned |

## Problems we expect, by protocol (before testing)

| # | Expected problem (engine limit) |
|---|---|
| 01 | 24 data bits + 1–3 gain pulses: ISR is 16-bit, so 2 pushes. PD_SCK must be low before any blocking PUSH (high > 60 us powers the chip down). |
| 02 | A 72-bit read is more than the 64-bit RX queue: the host must drain during the read. No presence = WAIT forever (no timeout). Reset needs 480 us loops (delay max 31 ticks). CRC-8 on the host. |
| 03 | 9 edge intervals per frame, 4-word queue: intervals must be packed into nibbles in the engine, or the host cannot keep up (one interval per ~36 us). Tick estimation (divide by 56) and CRC-4 on the host. |
| 04 | 40 bits = 3 words. No sensor = WAIT forever. Checksum on the host. |
| 05 | Manchester send and receive need both SMs. "No reply" needs a timeout, which WAIT does not have. Te = 416.67 us needs loops. |
| 06 | Manchester with a direction change in every acknowledge slot: many instructions. |
| 07 | 34-bit payload: 3 pushes. Waiting for the start bit while still clocking: no side-set, so clock and check in one loop. CRC-6 on the host. |
| 08 | Manchester decode by sampling at 1/4 and 3/4 of each bit. Toggle logic on the host. |
| 09 | End of frame is detected by silence: needs a counted timeout loop. 12/15/20-bit formats. |
| 10 | **Found:** truncated frame corrupts the next one (no WAIT timeout). Queue full stops reception. |
| 11 | Conversion wait up to 320 ms on a DATA line: WAIT forever if the sensor is missing. |
| 12 | **Found:** the jump table needs all 32 slots. The host must read 5+ words to get the current position. |
| 13 | **Found:** streaming at 1 MHz SPI leaves 61 us gaps: the LEDs latch after every 16 bits. Only 2.67 pixels fit in the queue. |
| 14 | 2.4 ms bits sampled at 1.05 ms: loops. Arbitration means watching the line while driving it. |
| 15 | No side-set: BCLK costs instructions. 1.536 Mbit/s continuous audio is far above what the host can push: short bursts only. |
| 16 | 2 Mbit/s raw data: only 64-bit bursts fit. Counting ones (decimation) inside the engine would need new hardware. |
| 17 | Open-drain / push-pull switching per bit, parity and T-bit. 12.5 MHz is impossible (4 clocks per period): reduced speed only. |
| 18 | 108+ bit frames versus a 4-word queue: reduced bit rate. Bit stuffing and CRC-15 on the host. ACK needs a shared open-drain line. |
| 19 | 48-bit commands, 136-bit responses, 4096-bit blocks: far beyond the queue. CRC7 / CRC16 on the host. |
| 20 | 11 inputs use almost every input pin (VSYNC on pin 17 is not visible to the logic analyzer). 2 bytes per pixel, 8 bytes of queue. XCLK cannot come from the engine (it would use a whole SM). |

## Findings that affect every protocol

- **No host reset of a state machine (found on hardware, 17 Dec).** Stopping and loading a new program keeps
  X, Y, ISR, OSR, queued words, IRQ flags and pin levels/directions from the previous program. On the board this
  made NEC read stale words and stall, and quadrature start at +1. Workaround in the loader: an 8-instruction
  clean-up program on both SMs, then the host drains stale RX words. RTL candidate: a "restart SM" command that
  clears registers and both queues.

## Order

1. Done: 10 NEC, 12 Quadrature, 13 WS2812 (simulation). Next: run them on the board with the ESP32.
2. Then the survey's order: 01 HX711, 04 DHT22, 02 1-Wire, 03 SENT.
3. Then 08, 09, 05, 14, 15, 18 (ESP32 can play the device).
4. Last: 06, 07, 11, 16, 17, 19, 20 (simulation first; real parts if bought).
