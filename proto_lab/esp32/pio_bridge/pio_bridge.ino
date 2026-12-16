// pio_bridge.ino: one ESP32 firmware for all protocol experiments.
//
// The ESP32 plays two roles at once:
//   HOST  : talks SPI to the PIO engine (like the RP2350 will)   -> commands x, load, set, run, push, read, status, clrirq
//   DEVICE: plays the other end of the protocol with hardware-timed peripherals
//           (RMT pulse generator / capture, GPIO, open-drain)    -> commands pulses, cap, capget, gpio, quad
//
// You type commands in the Serial Monitor (115200 baud, "Newline"), or Python (lab/bridge.py) sends them.
// Every command ends with a line "ok" or "err <reason>". Words and bytes are hex, everything else decimal.
//
// Wiring (one time, used by every protocol):
//   SPI to the engine : GPIO 5 -> JA1 CS_n, 18 -> JA2 SCK, 23 -> JA3 MOSI, 19 <- JA4 MISO, GND -- JA5
//   Device harness    : GPIO 26 -> JXADC1 (engine pin 15)   GPIO 27 -> JXADC2 (engine pin 16)
//                       GPIO 34 <- JC1 (engine pin 8)       GPIO 35 <- JC2 (engine pin 9)
//                       GPIO 32 <- JC3 (engine pin 10)
//                       GPIO 25 -- JB1 (engine pin 0)  open-drain, 4.7k pull-up to 3V3
//                       GPIO 33 -- JB2 (engine pin 1)  open-drain, 4.7k pull-up to 3V3

#include <SPI.h>
#include "soc/gpio_reg.h"

const int PIN_SCK = 18, PIN_MISO = 19, PIN_MOSI = 23, PIN_CS = 5;
uint32_t spiHz = 1000000;

// ---------------------------------------------------------------------
// SPI link to the engine
// ---------------------------------------------------------------------
void xfer(const uint8_t *tx, uint8_t *rx, int n) {
  SPI.beginTransaction(SPISettings(spiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_CS, LOW);
  delayMicroseconds(1);
  for (int i = 0; i < n; i++) rx[i] = SPI.transfer(tx[i]);
  delayMicroseconds(1);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  delayMicroseconds(2);
}
void writeInstr(uint8_t a, uint16_t ins) { uint8_t t[4] = {0x01, a, (uint8_t)(ins >> 8), (uint8_t)ins}, r[4]; xfer(t, r, 4); }
void setting(uint8_t sm, uint8_t sel, uint16_t v) { uint8_t t[5] = {0x02, sm, sel, (uint8_t)(v >> 8), (uint8_t)v}, r[5]; xfer(t, r, 5); }
void runMask(uint8_t m) { uint8_t t[2] = {0x03, m}, r[2]; xfer(t, r, 2); }
void pushWord(uint8_t sm, uint16_t w) { uint8_t t[4] = {0x04, sm, (uint8_t)(w >> 8), (uint8_t)w}, r[4]; xfer(t, r, 4); }
uint16_t readWord(uint8_t sm) { uint8_t t[4] = {0x05, sm, 0, 0}, r[4]; xfer(t, r, 4); return ((uint16_t)r[2] << 8) | r[3]; }
uint8_t status() { uint8_t t[2] = {0x06, 0x00}, r[2]; xfer(t, r, 2); return r[1]; }
void clearIrq(uint8_t m) { uint8_t t[2] = {0x07, m}, r[2]; xfer(t, r, 2); }

uint8_t txFullBit(uint8_t sm) { return sm ? 0x04 : 0x01; }
uint8_t rxDataBit(uint8_t sm) { return sm ? 0x08 : 0x02; }

// ---------------------------------------------------------------------
// Device side: RMT pulse generator and capture (10 MHz = 0.1 us resolution)
// ---------------------------------------------------------------------
const uint32_t RMT_HZ = 10000000;
const int MAX_SYM = 256;
rmt_data_t sym[MAX_SYM];
size_t capCount = 0;
int capPin = -1;

enum BridgeMode { PM_NONE, PM_RMT_TX, PM_RMT_RX, PM_GPIO };
BridgeMode pinMode_[40];

void releasePin(int pin) {
  if (pinMode_[pin] == PM_RMT_TX || pinMode_[pin] == PM_RMT_RX) rmtDeinit(pin);
  pinMode_[pin] = PM_NONE;
}

// Append one level for "ticks" (0.1 us units), splitting long levels into several symbols
int symCount; bool halfUsed;
bool addLevel(int level, uint32_t ticks) {
  while (ticks > 0) {
    uint32_t t = ticks > 32767 ? 32767 : ticks;
    ticks -= t;
    if (!halfUsed) {
      if (symCount >= MAX_SYM) return false;
      sym[symCount].level0 = level; sym[symCount].duration0 = t;
      sym[symCount].level1 = level; sym[symCount].duration1 = 0;
      halfUsed = true;
    } else {
      sym[symCount].level1 = level; sym[symCount].duration1 = t;
      symCount++;
      halfUsed = false;
    }
  }
  return true;
}

// ---------------------------------------------------------------------
// Command parsing
// ---------------------------------------------------------------------
char line[1024];
char *tok[200];
int ntok;

void split() {
  ntok = 0;
  char *p = strtok(line, " \t\r\n");
  while (p && ntok < 200) { tok[ntok++] = p; p = strtok(NULL, " \t\r\n"); }
}
uint32_t hx(int i) { return strtoul(tok[i], NULL, 16); }
long dec(int i) { return strtol(tok[i], NULL, 10); }

void ok() { Serial.println("ok"); }
void err(const char *m) { Serial.print("err "); Serial.println(m); }

bool needArgs(int n) {
  if (ntok < n) { err("missing arguments, type help"); return false; }
  return true;
}

void help() {
  Serial.println(
    "ENGINE (SPI host):\n"
    "  x <bytes..>                 raw SPI transaction, prints the reply bytes\n"
    "  load <addr> <w..>           write instructions from addr\n"
    "  set <sm> <sel> <w>          setting: 0 div, 1 pins, 2 exec, 3 wrap, 4 pc\n"
    "  run <mask>                  run mask (hex): 1 = SM0, 2 = SM1, 3 = both\n"
    "  push <sm> <w..>             push words (waits for room, up to 1 s)\n"
    "  rp <mask> <sm> <w..>        run, then push at once\n"
    "  read <sm> <n> <ms>          collect up to n words within ms (polls fast)\n"
    "  status                      status byte\n"
    "  clrirq <mask>               clear IRQ flags\n"
    "  spihz <hz>                  SPI clock (default 1000000; keep <= 6000000)\n"
    "DEVICE (protocol peer):\n"
    "  pulses <gpio> <lvl0> <us..> RMT: levels alternate from lvl0, durations in us (0.1 us steps)\n"
    "  cap <gpio> <idle_us>        arm RMT capture (ends after idle_us of no change, max 6500)\n"
    "  capget <ms>                 wait for the capture, print level:us pairs\n"
    "  gpio <gpio> <0|1|od0|od1|in>  drive push-pull, drive open-drain, or read\n"
    "  quad <states> <step_us>     drive A=GPIO26 B=GPIO27 through states (digits 0-3, bit0=A)\n"
    "  ping | help");
}

void cmd() {
  split();
  if (ntok == 0) return;
  const char *c = tok[0];

  if (!strcmp(c, "ping")) { Serial.println("pio_bridge 1"); ok(); }
  else if (!strcmp(c, "help")) { help(); ok(); }

  else if (!strcmp(c, "x")) {
    if (!needArgs(2)) return;
    uint8_t t[64], r[64]; int n = min(ntok - 1, 64);
    for (int i = 0; i < n; i++) t[i] = hx(i + 1);
    xfer(t, r, n);
    Serial.print("reply");
    for (int i = 0; i < n; i++) Serial.printf(" %02X", r[i]);
    Serial.println(); ok();
  }
  else if (!strcmp(c, "load")) {
    if (!needArgs(3)) return;
    int a = dec(1);
    for (int i = 2; i < ntok; i++) writeInstr(a + i - 2, hx(i));
    ok();
  }
  else if (!strcmp(c, "set")) {
    if (!needArgs(4)) return;
    setting(dec(1), dec(2), hx(3)); ok();
  }
  else if (!strcmp(c, "run")) {
    if (!needArgs(2)) return;
    runMask(hx(1)); ok();
  }
  else if (!strcmp(c, "push")) {
    if (!needArgs(3)) return;
    int sm = dec(1);
    for (int i = 2; i < ntok; i++) {
      uint32_t t0 = millis();
      while (status() & txFullBit(sm)) {
        if (millis() - t0 > 1000) { Serial.printf("pushed %d\n", i - 2); err("TX queue stayed full"); return; }
      }
      pushWord(sm, hx(i));
    }
    ok();
  }
  else if (!strcmp(c, "rp")) {               // run, then push at once (no USB delay in between)
    if (!needArgs(4)) return;
    runMask(hx(1));
    int sm = dec(2);
    for (int i = 3; i < ntok; i++) {
      uint32_t t0 = millis();
      while (status() & txFullBit(sm)) {
        if (millis() - t0 > 1000) { err("TX queue stayed full"); return; }
      }
      pushWord(sm, hx(i));
    }
    ok();
  }
  else if (!strcmp(c, "read")) {
    if (!needArgs(4)) return;
    int sm = dec(1), n = dec(2); uint32_t ms = dec(3);
    Serial.print("data");
    int got = 0; uint32_t t0 = millis();
    while (got < n && millis() - t0 < ms) {
      if (status() & rxDataBit(sm)) { Serial.printf(" %04X", readWord(sm)); got++; }
    }
    Serial.println(); ok();
  }
  else if (!strcmp(c, "status")) { Serial.printf("status %02X\n", status()); ok(); }
  else if (!strcmp(c, "clrirq")) { if (!needArgs(2)) return; clearIrq(hx(1)); ok(); }
  else if (!strcmp(c, "spihz")) { if (!needArgs(2)) return; spiHz = dec(1); ok(); }

  else if (!strcmp(c, "pulses")) {
    if (!needArgs(4)) return;
    int pin = dec(1), level = dec(2);
    symCount = 0; halfUsed = false;
    for (int i = 3; i < ntok; i++) {
      uint32_t ticks = (uint32_t)(atof(tok[i]) * 10.0 + 0.5);
      if (!addLevel(level, ticks)) { err("too many pulses"); return; }
      level ^= 1;
    }
    if (halfUsed) symCount++;
    int idle = level;                 // the line stays at the level after the last pulse
    if (pinMode_[pin] != PM_RMT_TX) {
      releasePin(pin);
      if (!rmtInit(pin, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_1, RMT_HZ)) { err("rmtInit tx failed"); return; }
      pinMode_[pin] = PM_RMT_TX;
    }
    rmtSetEOT(pin, idle);
    if (!rmtWrite(pin, sym, symCount, 5000)) { err("rmtWrite failed"); return; }
    ok();
  }
  else if (!strcmp(c, "cap")) {
    if (!needArgs(3)) return;
    int pin = dec(1); long idleUs = dec(2);
    if (idleUs > 6500) idleUs = 6500;
    if (pinMode_[pin] != PM_RMT_RX) {
      releasePin(pin);
      if (!rmtInit(pin, RMT_RX_MODE, RMT_MEM_NUM_BLOCKS_4, RMT_HZ)) { err("rmtInit rx failed"); return; }
      pinMode_[pin] = PM_RMT_RX;
    }
    rmtSetRxMaxThreshold(pin, (uint16_t)(idleUs * 10));
    capCount = MAX_SYM;
    capPin = pin;
    if (!rmtReadAsync(pin, sym, &capCount)) { err("rmtReadAsync failed"); return; }
    ok();
  }
  else if (!strcmp(c, "capget")) {
    if (!needArgs(2)) return;
    if (capPin < 0) { err("no capture armed"); return; }
    uint32_t t0 = millis();
    while (!rmtReceiveCompleted(capPin)) {
      if (millis() - t0 > (uint32_t)dec(1)) { err("capture timeout (nothing seen)"); return; }
    }
    Serial.print("cap");
    for (size_t i = 0; i < capCount; i++) {
      if (sym[i].duration0) Serial.printf(" %d:%.1f", sym[i].level0, sym[i].duration0 / 10.0);
      if (sym[i].duration1) Serial.printf(" %d:%.1f", sym[i].level1, sym[i].duration1 / 10.0);
    }
    Serial.println(); ok();
  }
  else if (!strcmp(c, "gpio")) {
    if (!needArgs(3)) return;
    int pin = dec(1); const char *m = tok[2];
    if (pinMode_[pin] != PM_GPIO) { releasePin(pin); pinMode_[pin] = PM_GPIO; }
    if (!strcmp(m, "0") || !strcmp(m, "1")) { pinMode(pin, OUTPUT); digitalWrite(pin, m[0] == '1'); }
    else if (!strcmp(m, "od0") || !strcmp(m, "od1")) { pinMode(pin, OUTPUT_OPEN_DRAIN); digitalWrite(pin, m[2] == '1'); }
    else if (!strcmp(m, "in")) { pinMode(pin, INPUT); Serial.printf("level %d\n", digitalRead(pin)); }
    else { err("mode must be 0, 1, od0, od1 or in"); return; }
    ok();
  }
  else if (!strcmp(c, "quad")) {
    if (!needArgs(3)) return;
    const char *s = tok[1]; long step = dec(2);
    for (int p : {26, 27}) { if (pinMode_[p] != PM_GPIO) { releasePin(p); pinMode_[p] = PM_GPIO; } pinMode(p, OUTPUT); }
    // A and B must change in the SAME instant: two digitalWrite calls leave a gap that the engine
    // (sampling every ~120 ns) sees as an extra state. One store to the GPIO output register sets both.
    const uint32_t m = (1u << 26) | (1u << 27);
    for (const char *q = s; *q; q++) {
      uint32_t v = *q - '0';
      if (v > 3) { err("states must be digits 0-3"); return; }
      REG_WRITE(GPIO_OUT_REG, (REG_READ(GPIO_OUT_REG) & ~m) | ((v & 1u) << 26) | (((v >> 1) & 1u) << 27));
      delayMicroseconds(step);
    }
    ok();
  }
  else err("unknown command, type help");
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);
  for (int i = 0; i < 40; i++) pinMode_[i] = PM_NONE;
  delay(300);
  Serial.println("\npio_bridge ready. Type help.");
}

void loop() {
  static int len = 0;
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      if (len) { line[len] = 0; cmd(); len = 0; }
    } else if (len < (int)sizeof(line) - 1) {
      line[len++] = ch;
    }
  }
}
