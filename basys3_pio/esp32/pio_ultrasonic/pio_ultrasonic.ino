// pio_ultrasonic.ino: read an HC-SR04 ultrasonic sensor THROUGH the PIO engine.
//
// The ESP32 never touches the sensor. It only talks SPI to the engine:
//   1. ESP32 -> SPI cmd 04: "measure" (any word into SM0's transmit queue)
//   2. SM0 program: TRIG pulse 16 us -> wait for ECHO high -> count microseconds while ECHO is high
//   3. SM0 pushes the count into its receive queue
//   4. ESP32 -> SPI cmd 06 (status) until "SM0 has data", then cmd 05 reads the count
//   distance in cm = echo time in us / 58.3
//
// Wiring:
//   ESP32 GPIO 5 / 18 / 23 / 19 / GND -> Basys 3 JA pins 1 / 2 / 3 / 4 / 5 (SPI, as before)
//   HC-SR04 VCC  -> ESP32 5V (VIN) pin       (the Basys 3 has no 5 V on its Pmods)
//   HC-SR04 GND  -> ESP32 GND
//   HC-SR04 TRIG -> Basys 3 JC pin 3          (engine pin 10, 3.3 V is enough for TRIG)
//   HC-SR04 ECHO -> 1 kOhm -> Basys 3 JXADC pin 2 (engine pin 16), and from that pin 2 kOhm -> GND
//                   (ECHO is 5 V. The divider makes it 3.3 V. Never connect ECHO directly.)
// Serial Monitor: 115200 baud.

#include <SPI.h>

const int PIN_SCK = 18, PIN_MISO = 19, PIN_MOSI = 23, PIN_CS = 5;
const uint32_t SPI_HZ = 1000000;

void xfer(const uint8_t *tx, uint8_t *rx, int n) {
  SPI.beginTransaction(SPISettings(SPI_HZ, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_CS, LOW);
  delayMicroseconds(2);
  for (int i = 0; i < n; i++) rx[i] = SPI.transfer(tx[i]);
  delayMicroseconds(2);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  delayMicroseconds(5);
}
void writeInstr(uint8_t a, uint16_t ins) { uint8_t t[4] = {0x01, a, (uint8_t)(ins >> 8), (uint8_t)ins}, r[4]; xfer(t, r, 4); }
void setting(uint8_t sm, uint8_t sel, uint16_t v) { uint8_t t[5] = {0x02, sm, sel, (uint8_t)(v >> 8), (uint8_t)v}, r[5]; xfer(t, r, 5); }
void runMask(uint8_t m) { uint8_t t[2] = {0x03, m}, r[2]; xfer(t, r, 2); }
void pushWord(uint8_t sm, uint16_t w) { uint8_t t[4] = {0x04, sm, (uint8_t)(w >> 8), (uint8_t)w}, r[4]; xfer(t, r, 4); }
uint16_t readWord(uint8_t sm) { uint8_t t[4] = {0x05, sm, 0, 0}, r[4]; xfer(t, r, 4); return ((uint16_t)r[2] << 8) | r[3]; }
uint8_t status() { uint8_t t[2] = {0x06, 0x00}, r[2]; xfer(t, r, 2); return r[1]; }

const uint8_t ST_SM0_RX_DATA = 0x02, ST_SM1_TX_FULL = 0x04;

// ---------------------------------------------------------------------
// The sensor program for SM0. One tick = 0.5 us (divider 25), so each
// loop (2 instructions) is exactly 1 us: the count comes out in microseconds.
// ---------------------------------------------------------------------
const uint16_t SONAR[10] = {
  0x80A0,   // 0: PULL block        wait until the ESP32 asks for a measurement
  0xFF01,   // 1: SET PINS,1 [31]   TRIG high for 32 ticks = 16 us
  0xE000,   // 2: SET PINS,0        TRIG low
  0x20A0,   // 3: WAIT 1 PIN 0      wait for ECHO to go high
  0xA02B,   // 4: MOV X, ~NULL      X = 0xFFFF
  0x00C7,   // 5: JMP PIN, 7        ECHO still high? -> count
  0x0008,   // 6: JMP 8             ECHO low: done
  0x0045,   // 7: JMP X--, 5        X = X - 1, loop (stops after 65,535 us)
  0xA0C9,   // 8: MOV ISR, ~X       ISR = 0xFFFF - X = microseconds counted
  0x8020    // 9: PUSH block        give it to the ESP32, then wrap to 0
};

void startEngine() {
  runMask(0x00);
  for (int a = 0; a < 10; a++) writeInstr(a, SONAR[a]);
  setting(0, 0, 25);       // divider 25: tick = 0.5 us
  setting(0, 1, 0x4140);   // SET base = pin 10 (TRIG, JC pin 3), IN base = pin 16 (ECHO, JXADC pin 2)
  setting(0, 2, 0x0781);   // JMP PIN tests pin 16 (ECHO); SET drives 1 pin
  setting(0, 3, 0x0009);   // wrap 0..9
  setting(0, 4, 0);        // start at address 0
  runMask(0x01);           // run SM0 only
  while (status() & ST_SM0_RX_DATA) readWord(0);   // empty any old reading
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== HC-SR04 through the PIO engine ===");
  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);

  // SPI link check (as in the other sketches)
  runMask(0x00);
  if (!(status() & ST_SM1_TX_FULL)) for (int i = 0; i < 4; i++) pushWord(1, 0);
  if (!(status() & ST_SM1_TX_FULL)) {
    Serial.println("SPI link: FAILED. Check JA wiring, GND, and that the FPGA is programmed.");
    while (true) delay(1000);
  }
  Serial.println("SPI link: OK. Loading the sensor program...");
  startEngine();
  Serial.println("Measuring 10 times per second.\n");
}

void loop() {
  pushWord(0, 1);                          // ask SM0 for one measurement
  uint32_t t0 = millis();
  bool got = false;
  while (millis() - t0 < 80) {             // the longest echo is about 38 ms
    if (status() & ST_SM0_RX_DATA) {
      uint16_t us = readWord(0);
      if (us >= 30000) {
        Serial.printf("echo %5u us -> out of range (nothing within about 4 m)\n", us);
      } else {
        Serial.printf("echo %5u us -> %6.1f cm\n", us, us / 58.3f);
      }
      got = true;
      break;
    }
    delayMicroseconds(200);
  }
  if (!got) {
    // SM0 is stuck in "WAIT 1 PIN 0": the ECHO line never went high.
    // WAIT has no timeout, so the ESP32 restarts SM0 by setting its PC to 0.
    Serial.println("no echo: check the sensor's 5 V, GND, TRIG and ECHO wires");
    setting(0, 4, 0);
  }
  delay(100);                              // the HC-SR04 needs about 60 ms between measurements
}
