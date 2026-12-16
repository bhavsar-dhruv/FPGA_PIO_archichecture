// pio_uart_test.ino: test the PIO engine's UART against the ESP32's own hardware UART.
//
//   SPI (Pmod JA)  : the ESP32 loads the program and moves data in and out (like the RP2350 will)
//   ESP32 UART2    : a separate, real UART on the other end of the wire (115200 baud, its own clock)
//
//   Test 1  FPGA TX -> ESP32:  push "hello" over SPI -> SM0 sends it on JC pin 1 -> ESP32 UART2 receives it
//   Test 2  ESP32 -> FPGA RX:  ESP32 UART2 sends "world" -> JXADC pin 1 -> SM1 receives it -> read over SPI
//   Test 3  both at the same time (full duplex)
//   Then:   type in the Serial Monitor; each character goes both ways.
//
// Wiring (classic ESP32 DevKit -> Basys 3):
//   GPIO 5  -> JA pin 1 (CS_n)        GPIO 26 (UART TX) -> JXADC pin 1 (engine pin 15, UART RX)
//   GPIO 18 -> JA pin 2 (SCK)         GPIO 25 (UART RX) <- JC pin 1    (engine pin 8,  UART TX)
//   GPIO 23 -> JA pin 3 (MOSI)        GND     -- JA pin 5
//   GPIO 19 <- JA pin 4 (MISO)        (remove the JC pin 1 -> JXADC pin 1 jumper)
// Serial Monitor: 115200 baud, "No Line Ending".

#include <SPI.h>

const int PIN_SCK = 18, PIN_MISO = 19, PIN_MOSI = 23, PIN_CS = 5;
const int PIN_UART_TX = 26;      // ESP32 -> engine pin 15
const int PIN_UART_RX = 25;      // engine pin 8 -> ESP32
const uint32_t SPI_HZ = 1000000;
const uint32_t UART_BAUD = 115200;   // the engine runs at 115,741 (divider 54): 0.5% apart, that is fine

// ---------------------------------------------------------------------
// SPI commands (same as pio_host.ino)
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
void writeInstr(uint8_t a, uint16_t ins) { uint8_t t[4] = {0x01, a, (uint8_t)(ins >> 8), (uint8_t)ins}, r[4]; xfer(t, r, 4); }
void setting(uint8_t sm, uint8_t sel, uint16_t v) { uint8_t t[5] = {0x02, sm, sel, (uint8_t)(v >> 8), (uint8_t)v}, r[5]; xfer(t, r, 5); }
void runMask(uint8_t m) { uint8_t t[2] = {0x03, m}, r[2]; xfer(t, r, 2); }
void pushWord(uint8_t sm, uint16_t w) { uint8_t t[4] = {0x04, sm, (uint8_t)(w >> 8), (uint8_t)w}, r[4]; xfer(t, r, 4); }
uint16_t readWord(uint8_t sm) { uint8_t t[4] = {0x05, sm, 0, 0}, r[4]; xfer(t, r, 4); return ((uint16_t)r[2] << 8) | r[3]; }
uint8_t status() { uint8_t t[2] = {0x06, 0x00}, r[2]; xfer(t, r, 2); return r[1]; }

const uint8_t ST_SM0_TX_FULL = 0x01, ST_SM1_TX_FULL = 0x04, ST_SM1_RX_DATA = 0x08;

const uint16_t PROGRAM[13] = {
  0xE001, 0x80A0, 0xE027, 0xE700, 0x6001, 0x0644, 0xE701,   // SM0: UART TX on pin 8
  0x2020, 0xEA27, 0x4001, 0x0649, 0x4068, 0x8020            // SM1: UART RX on pin 15
};

// ---------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------
String fpgaRx;     // bytes the engine received (read over SPI)
String espRx;      // bytes the ESP32's UART received from the engine

// Read every byte waiting in SM1's receive queue. Returns the last status byte.
// The engine's RX queue holds only 4 bytes, so this must run often: a full queue
// stalls SM1 and it misses the next start bit.
uint8_t pollFpgaRx() {
  uint8_t st = status();
  while (st & ST_SM1_RX_DATA) {
    fpgaRx += (char)(readWord(1) & 0xFF);
    st = status();
  }
  return st;
}
void pollEspRx() {
  while (Serial2.available()) espRx += (char)Serial2.read();
}
// Send one byte out of the engine's UART TX. Keeps reading the RX side while it waits.
void pushChar(char c) {
  while (true) {
    pollEspRx();
    if (!(pollFpgaRx() & ST_SM0_TX_FULL)) break;
  }
  pushWord(0, (uint8_t)c);
}
void printBytes(const char *label, const String &s) {
  Serial.printf("  %s \"%s\" =", label, s.c_str());
  for (unsigned i = 0; i < s.length(); i++) Serial.printf(" %02X", (uint8_t)s[i]);
  Serial.println();
}
// Wait until both strings are long enough, or the timeout passes
void collect(unsigned wantFpga, unsigned wantEsp, uint32_t timeoutMs) {
  uint32_t t0 = millis();
  while ((fpgaRx.length() < wantFpga || espRx.length() < wantEsp) && millis() - t0 < timeoutMs) {
    pollFpgaRx();
    pollEspRx();
  }
}
bool check(const char *name, const String &got, const char *want) {
  bool ok = (got == want);
  Serial.printf("%s: %s\n", name, ok ? "PASS" : "FAIL");
  printBytes("got ", got);
  if (!ok) { String w(want); printBytes("want", w); }
  return ok;
}

// ---------------------------------------------------------------------
void setup() {
  Serial.begin(115200);
  delay(1500);
  Serial.println("\n=== PIO engine UART test against the ESP32's UART ===");

  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);
  Serial2.begin(UART_BAUD, SERIAL_8N1, PIN_UART_RX, PIN_UART_TX);

  // SPI link check (same as pio_host.ino)
  runMask(0x00);
  if (!(status() & ST_SM1_TX_FULL)) for (int i = 0; i < 4; i++) pushWord(1, 0);
  if (!(status() & ST_SM1_TX_FULL)) {
    Serial.println("SPI link: FAILED. Check JA wiring, GND, and that the FPGA is programmed.");
    while (true) delay(1000);
  }
  Serial.println("SPI link: OK");

  // Program, settings, start SM0 (TX line goes high) then both
  for (int a = 0; a < 13; a++) writeInstr(a, PROGRAM[a]);
  setting(0, 0, 54); setting(0, 1, 0x0108); setting(0, 3, 0x0106); setting(0, 4, 0);
  setting(1, 0, 54); setting(1, 1, 0x3C00); setting(1, 3, 0x070C); setting(1, 4, 7);
  runMask(0x01);
  delay(2);
  runMask(0x03);
  delay(2);
  // Throw away anything seen while starting (the TX line was low before SM0 ran)
  pollFpgaRx(); fpgaRx = "";
  delay(5);
  while (Serial2.available()) Serial2.read();

  int passed = 0;

  // Test 1: engine TX -> ESP32 UART
  espRx = "";
  for (const char *p = "hello"; *p; p++) pushChar(*p);
  collect(0, 5, 50);
  passed += check("Test 1  engine TX -> ESP32 RX  ", espRx, "hello");

  // Test 2: ESP32 UART -> engine RX
  fpgaRx = "";
  Serial2.write((const uint8_t *)"world", 5);
  collect(5, 0, 50);
  passed += check("Test 2  ESP32 TX  -> engine RX ", fpgaRx, "world");

  // Test 3: both directions at the same time
  fpgaRx = ""; espRx = "";
  Serial2.write((const uint8_t *)"FULL-DUPLEX", 11);
  for (const char *p = "both ways!!"; *p; p++) pushChar(*p);
  collect(11, 11, 100);
  passed += check("Test 3a full duplex, engine RX ", fpgaRx, "FULL-DUPLEX");
  passed += check("Test 3b full duplex, ESP32 RX  ", espRx, "both ways!!");

  Serial.printf("\nResult: %d / 4 passed\n", passed);
  Serial.println("Now type text: it is sent both ways, and both results are printed.\n");
  fpgaRx = ""; espRx = "";
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    Serial2.write((uint8_t)c);   // ESP32 UART -> engine RX
    pushChar(c);                 // engine TX  -> ESP32 UART
  }
  pollFpgaRx();
  pollEspRx();
  // Print complete lines after a short quiet gap
  static uint32_t lastChange = 0;
  static unsigned lastLen = 0;
  if (fpgaRx.length() + espRx.length() != lastLen) { lastLen = fpgaRx.length() + espRx.length(); lastChange = millis(); }
  if (lastLen && millis() - lastChange > 20) {
    if (fpgaRx.length()) printBytes("engine RX got", fpgaRx);
    if (espRx.length())  printBytes("ESP32 RX got ", espRx);
    fpgaRx = ""; espRx = ""; lastLen = 0;
  }
}
