// pio_host.ino: the ESP32 plays the RP2350.
// It loads the UART program into the PIO engine on the Basys 3 over SPI,
// runs a self-test, then echoes whatever you type in the Serial Monitor
// through the engine's UART (needs the loopback jumper JC pin 1 -> JXADC pin 1).
//
// Board: classic ESP32 DevKit (ESP32-WROOM). Serial Monitor: 115200 baud.
//
// Wiring (ESP32 -> Basys 3 Pmod JA):
//   GPIO 5  -> JA pin 1 (CS_n)
//   GPIO 18 -> JA pin 2 (SCK)
//   GPIO 23 -> JA pin 3 (MOSI)
//   GPIO 19 <- JA pin 4 (MISO)
//   GND     -- JA pin 5 (GND)

#include <SPI.h>

const int PIN_SCK  = 18;
const int PIN_MISO = 19;
const int PIN_MOSI = 23;
const int PIN_CS   = 5;
const uint32_t SPI_HZ = 1000000;   // 1 MHz. The engine's limit is about 6 MHz.

// ---------------------------------------------------------------------
// One SPI transaction: CS_n low, n bytes out and in, CS_n high
// ---------------------------------------------------------------------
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

// ---------------------------------------------------------------------
// The 7 engine commands (see ENGINE_EXPLAINED.md, part 4)
// ---------------------------------------------------------------------
void writeInstr(uint8_t addr, uint16_t ins) {                   // 01
  uint8_t t[4] = {0x01, addr, (uint8_t)(ins >> 8), (uint8_t)ins}, r[4];
  xfer(t, r, 4);
}
void setting(uint8_t sm, uint8_t sel, uint16_t v) {              // 02
  uint8_t t[5] = {0x02, sm, sel, (uint8_t)(v >> 8), (uint8_t)v}, r[5];
  xfer(t, r, 5);
}
void runMask(uint8_t mask) {                                     // 03
  uint8_t t[2] = {0x03, mask}, r[2];
  xfer(t, r, 2);
}
void pushWord(uint8_t sm, uint16_t w) {                          // 04
  uint8_t t[4] = {0x04, sm, (uint8_t)(w >> 8), (uint8_t)w}, r[4];
  xfer(t, r, 4);
}
uint16_t readWord(uint8_t sm) {                                  // 05
  uint8_t t[4] = {0x05, sm, 0x00, 0x00}, r[4];
  xfer(t, r, 4);
  return ((uint16_t)r[2] << 8) | r[3];
}
uint8_t status() {                                               // 06
  uint8_t t[2] = {0x06, 0x00}, r[2];
  xfer(t, r, 2);
  return r[1];
}

// Status bits
const uint8_t ST_SM0_TX_FULL = 0x01;
const uint8_t ST_SM0_RX_DATA = 0x02;
const uint8_t ST_SM1_TX_FULL = 0x04;
const uint8_t ST_SM1_RX_DATA = 0x08;

// ---------------------------------------------------------------------
// UART send (SM0, addresses 0-6) and UART receive (SM1, addresses 7-12)
// ---------------------------------------------------------------------
const uint16_t PROGRAM[13] = {
  0xE001, 0x80A0, 0xE027, 0xE700, 0x6001, 0x0644, 0xE701,   // UART TX
  0x2020, 0xEA27, 0x4001, 0x0649, 0x4068, 0x8020            // UART RX
};

// Read every received byte that is waiting, and print it
void drainRx() {
  while (status() & ST_SM1_RX_DATA) {
    uint16_t w = readWord(1);
    char c = (char)(w & 0xFF);
    Serial.printf("RX: 0x%02X '%c'\n", w & 0xFF, (c >= 32 && c < 127) ? c : '.');
  }
}

void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== PIO engine host (ESP32) ===");

  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);

  // --- Step 1: is the SPI link alive? -------------------------------
  // Stop both SMs. Push 4 words into SM1's transmit queue: the UART RX
  // program never reads that queue, so the words just sit there. If the
  // link works in both directions, status bit 2 ("SM1 TX full") reads 1.
  runMask(0x00);
  uint8_t st = status();
  Serial.printf("Status before: 0x%02X\n", st);
  if (!(st & ST_SM1_TX_FULL)) {
    for (int i = 0; i < 4; i++) pushWord(1, 0x0000);
  }
  st = status();
  Serial.printf("Status after 4 pushes to SM1: 0x%02X\n", st);
  if (st & ST_SM1_TX_FULL) {
    Serial.println("SPI link: OK (both directions)");
  } else {
    Serial.println("SPI link: FAILED. Check wiring, GND, and that the FPGA is programmed.");
    Serial.println("Stopping here.");
    while (true) delay(1000);
  }

  // --- Step 2: load the program ----------------------------------
  for (int a = 0; a < 13; a++) writeInstr(a, PROGRAM[a]);

  // --- Step 3: settings (divider 54 at 50 MHz = 115,741 baud) ----
  setting(0, 0, 54);       // SM0 divider
  setting(0, 1, 0x0108);   // SM0 OUT base = SET base = pin 8 (JC pin 1)
  setting(0, 3, 0x0106);   // SM0 wrap 1..6
  setting(0, 4, 0);        // SM0 starts at address 0
  setting(1, 0, 54);       // SM1 divider
  setting(1, 1, 0x3C00);   // SM1 IN base = pin 15 (JXADC pin 1)
  setting(1, 3, 0x070C);   // SM1 wrap 7..12
  setting(1, 4, 7);        // SM1 starts at address 7

  // --- Step 4: start SM0 first (TX line goes high), then both -----
  runMask(0x01);
  delay(1);
  runMask(0x03);
  delay(1);
  drainRx();               // throw away anything seen while starting

  // --- Step 5: self-test through the loopback jumper ---------------
  const char *msg = "PIO!";
  for (int i = 0; i < 4; i++) pushWord(0, (uint8_t)msg[i]);
  delay(2);                // 4 frames x 87 us = 0.35 ms
  int ok = 0;
  for (int i = 0; i < 4; i++) {
    if (!(status() & ST_SM1_RX_DATA)) break;
    uint16_t w = readWord(1);
    Serial.printf("Self-test RX %d: 0x%04X\n", i, w);
    if (w == (uint8_t)msg[i]) ok++;
  }
  Serial.printf("Self-test: %s (%d/4 bytes)\n", ok == 4 ? "PASS" : "FAIL", ok);
  if (ok != 4) Serial.println("Check the loopback jumper: JC pin 1 -> JXADC pin 1.");

  Serial.println("Type text in the Serial Monitor. It goes out of the engine's UART and comes back.");
}

void loop() {
  while (Serial.available()) {
    uint8_t c = Serial.read();
    while (status() & ST_SM0_TX_FULL) drainRx();   // wait for room, keep reading meanwhile
    pushWord(0, c);
    drainRx();
  }
  drainRx();
  delay(1);
}
