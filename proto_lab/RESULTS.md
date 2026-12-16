# Protocol lab results

Path: SIM = RTL simulation with a device model, ESP32 = FPGA + ESP32 playing the device, REAL = FPGA + the real part.

| Date (UTC) | # | Protocol | Path | Test | Result | Words /32 | Problems and notes |
|---|---|---|---|---|---|---|---|
| 2026-12-16 19:44 | 10 | NEC IR receive | SIM | all cases | PASS + findings | 22 | FINDING: E: after a truncated frame the next valid frame came out as ['0xed12', '0xc430'] (expected ['0xef10', '0xaa55']): WAIT has no timeout, so SM0 stayed inside the bit loop; time scaled 1/20 |
| 2026-12-16 19:44 | 12 | Quadrature A/B | SIM | all cases | PASS | 32 |  |
| 2026-12-16 19:44 | 13 | WS2812B LEDs | SIM | all cases | PASS + findings | 10 | FINDING: B 8 pixels streamed by the host: 8 low gaps out of tolerance in total, longest 61.0 us; FINDING: B 8 pixels streamed by the host: bit 63: low 1.00 us (want 0.45+-0.15); FINDING: B 8 pixels streamed by the host: bit 79: low 61.0 us: LEDs latch here (host underrun) |
| 2026-12-16 19:46 | 10 | NEC IR receive | ESP32 | all cases | FAIL | 22 | A: got ['0xca34', '0x5da2'], expected ['0xcb34', '0x5da2']; FINDING: E: after a truncated frame the next valid frame came out as ['0xec12', '0xc430'] (expected ['0xef10', '0xaa55']): WAIT has no timeout, so SM0 stayed inside the bit loop |
| 2026-12-16 19:46 | 12 | Quadrature A/B | ESP32 | all cases | PASS | 32 |  |
| 2026-12-16 19:46 | 13 | WS2812B LEDs | ESP32 | all cases | PASS + findings | 10 | FINDING: B 8 pixels streamed by the host: 8 low gaps out of tolerance in total, longest 83.5 us; FINDING: B 8 pixels streamed by the host: bit 63: low 22.60 us (want 0.45+-0.15); FINDING: B 8 pixels streamed by the host: bit 79: low 79.8 us: LEDs latch here (host underrun) |
| 2026-12-16 20:21 | 10 | NEC IR receive | SIM | all cases | PASS + findings | 22 | FINDING: E: after a truncated frame the next valid frame came out as ['0xed12', '0xc430'] (expected ['0xef10', '0xaa55']): WAIT has no timeout, so SM0 stayed inside the bit loop; time scaled 1/20 |
| 2026-12-16 20:21 | 12 | Quadrature A/B | SIM | all cases | PASS | 32 |  |
| 2026-12-16 20:21 | 13 | WS2812B LEDs | SIM | all cases | PASS + findings | 10 | FINDING: B 8 pixels streamed by the host: 8 low gaps out of tolerance in total, longest 61.0 us; FINDING: B 8 pixels streamed by the host: bit 63: low 1.00 us (want 0.45+-0.15); FINDING: B 8 pixels streamed by the host: bit 79: low 61.0 us: LEDs latch here (host underrun) |
| 2026-12-16 20:31 | 10 | NEC IR receive | ESP32 | all cases | PASS + findings | 22 | FINDING: E: after a truncated frame the next valid frame came out as ['0xed12', '0xc430'] (expected ['0xef10', '0xaa55']): WAIT has no timeout, so SM0 stayed inside the bit loop |
| 2026-12-16 20:31 | 12 | Quadrature A/B | ESP32 | all cases | PASS | 32 |  |
| 2026-12-16 20:31 | 13 | WS2812B LEDs | ESP32 | all cases | PASS + findings | 10 | FINDING: B 8 pixels streamed by the host: 8 low gaps out of tolerance in total, longest 82.4 us; FINDING: B 8 pixels streamed by the host: bit 63: low 22.70 us (want 0.45+-0.15); FINDING: B 8 pixels streamed by the host: bit 79: low 79.8 us: LEDs latch here (host underrun) |
