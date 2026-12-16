# Protocol lab plan for the 20 survey interfaces

[17 December report](FPGA_Lab_2026-12-17.md) · [PDF](FPGA_Lab_2026-12-17.pdf)

The team reports ten successful FPGA transactions. The three original suites have separate saved results. Each remaining row describes a proposed experiment. Physical devices may need a different harness or line interface.

## The three pathways

| Path | Who plays the device | What it proves | Cost |
|---|---|---|---|
| **1 SIM** | A Python model in cocotb, on the real engine RTL | The program logic, timing in ticks, edge cases | Free, every protocol, run first |
| **2 ESP32** | The ESP32's hardware-timed peripherals (RMT, I2S, TWAI, GPIO) on the harness wires | Real pins, real clocks, real host (SPI) timing | Depends on peer and pin mapping |
| **3 REAL** | The actual part (sensor, LED, remote, card) | Interoperability with a real device | A few cheap modules |

## Status of the 20

| # | Protocol | Engine pins | SIM (path 1) | ESP32 (path 2) | Real part or interface requirement | Status |
|---|---|---|---|---|---|---|
| 01 | HX711 | 9 PD_SCK out, 16 DOUT in | Decode signed 24-bit samples. Check 25, 26 and 27 edges. Stall only with clock low. | Add a clock-responsive device on GPIO35 in and GPIO27 out. Start slowly or use a real ADC. | HX711 module, VCC 3.3 V | next |
| 02 | 1-Wire (DS18B20) | 0 DQ (open-drain) | Reset, presence, single-device selection and nine-byte CRC read. Test no presence. | Use a powered DS18B20 or local timed responder. Drain the 8-byte queue during the read. | DS18B20 + 4.7k pull-up | next |
| 03 | SENT | 15 in (logic injection) | RTL pass | Team pass. Fixed tick, raw nibbles | TLE4998S is hard to buy | interactive |
| 04 | DHT22 | 15 in (logic injection) | RTL pass | Team pass. Response only | DHT22 / AM2302, 10k pull-up | interactive |
| 05 | DALI | 15 in (logic injection) | RTL pass | Team pass. Forward frame only | Needs a DALI bus supply: skip | interactive |
| 06 | UNI/O | 0 SCIO (open-drain) | Read address 0x12. Check Manchester timing, missing SAK and driver overlap. | Requires a timed SCIO handoff. Begin with an EEPROM model or second FPGA. | 11AA010 in TO-92 | planned |
| 07 | BiSS C | 9 MA out, 16 SLO in | Vary ACK delay, then decode position, flags and CRC across three words. | Reuse the HX711 pair with a synchronous encoder model. Add differential interface for a real encoder. | Encoders are expensive: skip | planned |
| 08 | RC5 IR | 15 in (logic injection) | RTL pass | Team pass. Fixed toggle | 36 kHz receiver + Philips remote | interactive |
| 09 | SIRC IR | 15 in (logic injection) | RTL pass | Team pass. 12-bit frame | 40 kHz receiver + Sony remote | interactive |
| 10 | NEC IR | 15 in (logic injection) | RTL pass | Team pass. Frame and inverse bytes | VS1838B receiver + any NEC remote | interactive |
| 11 | SHT1x | 9 SCK out, 0 DATA (open-drain) | Send 0x03, check ninth-clock ACK, delayed readiness and two bytes. Test timeout. | Add a local device state machine for SCK and bidirectional data. | Obsolete part: SIM/ESP32 only | planned |
| 12 | Quadrature | 15 A, 16 B | RTL pass | Team pass. Signed position and IRQ | KY-040 encoder at 3.3 V | interactive |
| 13 | WS2812B | 8 DIN | RTL pass | Team pass. Two preloaded pixels | WS2812B pixels (+ 74AHCT125) | interactive |
| 14 | HDMI-CEC | 15 in (logic injection) | RTL pass | Team pass. Passive poll | Real TVs: skip (risk) | interactive |
| 15 | I2S | 8 BCLK, 9 WS, 10 SD | Send 0x1234 left and 0xFEDC right. Verify WS offset before streaming. | Add I2S receive support on GPIO34, GPIO35 and GPIO32. Preload a short stereo burst. | MAX98357A amplifier | next |
| 16 | PDM | 9 CLK out, 16 DATA in | Sample a known 64-bit pattern against a generated clock. Sweep sample phase. | Use a synchronous pattern source, FPGA peer or PDM mic. Measure the first dropped bit. | MP34DT01/06 breakout | planned |
| 17 | I3C | 0 SDA, 1 SCL | Model one SDR transfer, odd parity and line handoff. Start at reduced speed. | Use a simulated target or second FPGA first. The current bridge cannot serve as an I3C target. | LSM6DSV16X breakout (later) | planned |
| 18 | Classical CAN | 15 in (logic injection) | RTL pass | Team pass. One-byte passive capture | 2 x SN65HVD230 (not TJA1050: 5 V) | interactive |
| 19 | SD (native) | 8 CLK, 0 CMD, 1 DAT0 | Model CMD8 echo, delayed response and bad CRC. Add block reads after buffer analysis. | Begin in simulation. A full 512-byte block takes 64 FIFO capacities. | microSD breakout **without** 5 V regulator/shifter | planned |
| 20 | Parallel camera | 0-7 D, 15 PCLK, 16 HREF, 17 VSYNC | Capture a short pixel ramp and check row boundaries. Sweep the pixel clock phase. | Use a second FPGA or add a parallel source. P17 is outside the current analyzer mapping. | OV7670 (XCLK from ESP32 LEDC, setup by ESP32) | planned |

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

## Suggested parallel bench work

1. Clocked devices on bench 1. Start with 01 HX711, then 07 BiSS C.
2. Bidirectional sensors on bench 2. Start with 02 DS18B20, then 11 SHT1x.
3. Streaming on bench 3. Start with 15 I²S bursts, then 16 PDM.
4. Model 06 UNI/O, 17 I3C, 19 native SD and 20 parallel camera before committing to a device implementation.

The workbench uses one selected bench at a time per server. These are separate development assignments. Keep the seven new receive probes distinct from complete device implementations.
