#include <SPI.h>

#define PIN_SCK 18
#define PIN_MISO 19
#define PIN_MOSI 23
#define PIN_CS 5
#define PIN_GDO0 4
#define PIN_GDO2 16
#define PIN_IR_LED 17
#define PIN_IR_RX 27
#define SERIAL_BAUD 115200
#define XTAL_HZ 26000000UL
#define MAX_TIMINGS 4096
#define RX_GAP_US 12000UL
#define RX_MIN_PULSES 16
#define IR_CARRIER_HZ 38000

volatile uint32_t rxTimes[MAX_TIMINGS];
volatile uint16_t rxCount = 0;
volatile uint32_t rxLast = 0;
volatile bool rxActive = false;
uint32_t freqHz = 433920000UL;
int32_t txBuf[MAX_TIMINGS];
uint16_t txCount = 0;
uint16_t txWant = 0;
uint16_t txRepeat = 1;
uint16_t txGapMs = 120;
bool txRawMode = false;
bool irRawMode = false;
uint32_t irCarrier = IR_CARRIER_HZ;
String lineBuf = "";

uint8_t ccRead(uint8_t addr) {
  digitalWrite(PIN_CS, LOW);
  while (digitalRead(PIN_MISO)) {}
  SPI.transfer(addr | 0x80);
  uint8_t v = SPI.transfer(0);
  digitalWrite(PIN_CS, HIGH);
  return v;
}

void ccWrite(uint8_t addr, uint8_t v) {
  digitalWrite(PIN_CS, LOW);
  while (digitalRead(PIN_MISO)) {}
  SPI.transfer(addr);
  SPI.transfer(v);
  digitalWrite(PIN_CS, HIGH);
}

void ccStrobe(uint8_t cmd) {
  digitalWrite(PIN_CS, LOW);
  while (digitalRead(PIN_MISO)) {}
  SPI.transfer(cmd);
  digitalWrite(PIN_CS, HIGH);
}

void ccSetFreq(uint32_t hz) {
  freqHz = hz;
  uint32_t f = (uint32_t)(((uint64_t)hz << 16) / XTAL_HZ);
  ccStrobe(0x36);
  ccWrite(0x0D, (f >> 16) & 0xFF);
  ccWrite(0x0E, (f >> 8) & 0xFF);
  ccWrite(0x0F, f & 0xFF);
  ccStrobe(0x33);
}

void ccInit() {
  pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_CS, HIGH);
  pinMode(PIN_GDO0, INPUT);
  pinMode(PIN_GDO2, INPUT);
  pinMode(PIN_IR_LED, OUTPUT);
  digitalWrite(PIN_IR_LED, LOW);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_CS);
  SPI.beginTransaction(SPISettings(4000000, MSBFIRST, SPI_MODE0));
  ccStrobe(0x30);
  delay(10);
  ccWrite(0x00, 0x0D);
  ccWrite(0x01, 0x2E);
  ccWrite(0x02, 0x06);
  ccWrite(0x03, 0x47);
  ccWrite(0x04, 0xD3);
  ccWrite(0x05, 0x91);
  ccWrite(0x06, 0xFF);
  ccWrite(0x07, 0x04);
  ccWrite(0x08, 0x32);
  ccWrite(0x09, 0x00);
  ccWrite(0x0A, 0x00);
  ccWrite(0x0B, 0x06);
  ccWrite(0x0C, 0x00);
  ccWrite(0x10, 0xC7);
  ccWrite(0x11, 0x00);
  ccWrite(0x12, 0xB0);
  ccWrite(0x13, 0x32);
  ccWrite(0x14, 0x07);
  ccWrite(0x15, 0x00);
  ccWrite(0x16, 0x07);
  ccWrite(0x17, 0x30);
  ccWrite(0x18, 0x18);
  ccWrite(0x19, 0x16);
  ccWrite(0x1A, 0x6C);
  ccWrite(0x1B, 0x43);
  ccWrite(0x1C, 0x40);
  ccWrite(0x1D, 0x91);
  ccWrite(0x1E, 0x87);
  ccWrite(0x1F, 0x6B);
  ccWrite(0x20, 0xF8);
  ccWrite(0x21, 0x56);
  ccWrite(0x22, 0x10);
  ccWrite(0x23, 0xA9);
  ccWrite(0x24, 0x0A);
  ccWrite(0x25, 0x20);
  ccWrite(0x26, 0x0D);
  ccWrite(0x2C, 0x81);
  ccWrite(0x2D, 0x35);
  ccWrite(0x2E, 0x09);
  ccSetFreq(freqHz);
  ccStrobe(0x36);
}

int readRssi() {
  int raw = ccRead(0x34);
  if (raw >= 128) raw -= 256;
  return raw / 2 - 74;
}

void IRAM_ATTR onGdo0() {
  if (!rxActive) return;
  uint32_t now = micros();
  if (rxLast != 0 && rxCount < MAX_TIMINGS) {
    rxTimes[rxCount++] = now - rxLast;
  }
  rxLast = now;
}

void rxStart(uint32_t hz) {
  ccSetFreq(hz);
  rxCount = 0;
  rxLast = 0;
  pinMode(PIN_GDO0, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_GDO0), onGdo0, CHANGE);
  ccStrobe(0x34);
  rxActive = true;
}

void rxStop() {
  rxActive = false;
  detachInterrupt(digitalPinToInterrupt(PIN_GDO0));
  ccStrobe(0x36);
}

void sendCaptured() {
  uint16_t n = rxCount;
  int level = digitalRead(PIN_GDO0);
  Serial.print("RX_BEGIN ");
  Serial.print(freqHz);
  Serial.print(" ");
  Serial.println(n);
  uint16_t sent = 0;
  while (sent < n) {
    Serial.print("RX_DATA");
    for (uint16_t i = 0; i < 64 && sent < n; i++, sent++) {
      int32_t t = (int32_t)rxTimes[sent];
      bool high = ((n - sent) % 2 == 0) ? (level == HIGH) : (level != HIGH);
      Serial.print(" ");
      Serial.print(high ? t : -t);
    }
    Serial.println();
  }
  Serial.println("RX_END");
  rxCount = 0;
  rxLast = 0;
}

void txRaw(uint32_t hz, int32_t *timings, uint16_t count, uint16_t repeat, uint16_t gapMs) {
  ccSetFreq(hz);
  detachInterrupt(digitalPinToInterrupt(PIN_GDO0));
  pinMode(PIN_GDO0, OUTPUT);
  digitalWrite(PIN_GDO0, LOW);
  ccStrobe(0x35);
  delayMicroseconds(700);
  for (uint16_t r = 0; r < repeat; r++) {
    for (uint16_t i = 0; i < count; i++) {
      int32_t t = timings[i];
      digitalWrite(PIN_GDO0, t > 0 ? HIGH : LOW);
      uint32_t wait = t > 0 ? (uint32_t)t : (uint32_t)(-t);
      if (wait > 16000) delay(wait / 1000);
      else delayMicroseconds(wait);
    }
    digitalWrite(PIN_GDO0, LOW);
    if (r + 1 < repeat) delay(gapMs);
  }
  ccStrobe(0x36);
  pinMode(PIN_GDO0, INPUT);
}

uint16_t buildPrinceton(uint64_t key, uint8_t bits, uint16_t te, int32_t *out) {
  uint16_t n = 0;
  for (int i = bits - 1; i >= 0; i--) {
    if ((key >> i) & 1) {
      out[n++] = te * 3;
      out[n++] = -te;
    } else {
      out[n++] = te;
      out[n++] = -te * 3;
    }
  }
  out[n++] = te;
  out[n++] = -(int32_t)te * 31;
  return n;
}

void irPulse(uint32_t us, bool on) {
  if (!on) {
    digitalWrite(PIN_IR_LED, LOW);
    if (us > 16000) delay(us / 1000);
    else delayMicroseconds(us);
    return;
  }
  uint32_t half = 500000UL / irCarrier;
  uint32_t end = micros() + us;
  while ((int32_t)(end - micros()) > 0) {
    digitalWrite(PIN_IR_LED, HIGH);
    delayMicroseconds(half);
    digitalWrite(PIN_IR_LED, LOW);
    delayMicroseconds(half);
  }
}

void irSendTimings(int32_t *timings, uint16_t count, uint16_t repeat) {
  for (uint16_t r = 0; r < repeat; r++) {
    for (uint16_t i = 0; i < count; i++) {
      irPulse(timings[i] > 0 ? timings[i] : -timings[i], timings[i] > 0);
    }
    if (r + 1 < repeat) delay(110);
  }
  digitalWrite(PIN_IR_LED, LOW);
}

uint16_t buildNec(uint8_t addr, uint8_t cmd, bool samsung, int32_t *out) {
  uint8_t payload[4];
  uint16_t n = 0;
  if (samsung) {
    payload[0] = addr; payload[1] = addr; payload[2] = cmd; payload[3] = ~cmd;
    out[n++] = 4500; out[n++] = -4500;
  } else {
    payload[0] = addr; payload[1] = ~addr; payload[2] = cmd; payload[3] = ~cmd;
    out[n++] = 9000; out[n++] = -4500;
  }
  for (uint8_t b = 0; b < 4; b++) {
    for (uint8_t i = 0; i < 8; i++) {
      out[n++] = 560;
      out[n++] = ((payload[b] >> i) & 1) ? -1690 : -560;
    }
  }
  out[n++] = 560;
  return n;
}

String wordAt(String s, int idx) {
  int start = 0;
  for (int i = 0; i < idx; i++) {
    int sp = s.indexOf(' ', start);
    if (sp < 0) return "";
    start = sp + 1;
  }
  int sp = s.indexOf(' ', start);
  return sp < 0 ? s.substring(start) : s.substring(start, sp);
}

void handleLine(String line) {
  line.trim();
  if (line.length() == 0) return;
  String cmd = wordAt(line, 0);
  if (cmd == "PING") {
    Serial.println("OK KILLSIS-BRIDGE 1");
  } else if (cmd == "FREQ") {
    ccSetFreq((uint32_t)wordAt(line, 1).toInt());
    Serial.print("OK FREQ ");
    Serial.println(freqHz);
  } else if (cmd == "RSSI") {
    ccStrobe(0x34);
    delay(2);
    Serial.print("OK RSSI ");
    Serial.println(readRssi());
    if (!rxActive) ccStrobe(0x36);
  } else if (cmd == "RX_START") {
    rxStart((uint32_t)wordAt(line, 1).toInt());
    Serial.println("OK RX");
  } else if (cmd == "RX_STOP") {
    rxStop();
    Serial.println("OK STOP");
  } else if (cmd == "TX_RAW") {
    freqHz = (uint32_t)wordAt(line, 1).toInt();
    txRepeat = wordAt(line, 2).toInt();
    txGapMs = wordAt(line, 3).toInt();
    txWant = wordAt(line, 4).toInt();
    txCount = 0;
    txRawMode = true;
    irRawMode = false;
    Serial.println("OK READY");
  } else if (cmd == "TX_DATA" || cmd == "IR_DATA") {
    int pos = line.indexOf(' ');
    while (pos >= 0 && txCount < MAX_TIMINGS) {
      int next = line.indexOf(' ', pos + 1);
      String tok = next < 0 ? line.substring(pos + 1) : line.substring(pos + 1, next);
      if (tok.length()) txBuf[txCount++] = tok.toInt();
      pos = next;
    }
  } else if (cmd == "TX_GO") {
    if (!txRawMode || txCount < txWant) {
      Serial.println("ERR incomplete TX data");
    } else {
      txRaw(freqHz, txBuf, txWant, txRepeat, txGapMs);
      Serial.println("OK SENT");
    }
    txRawMode = false;
  } else if (cmd == "TX_KEY") {
    uint32_t hz = (uint32_t)wordAt(line, 1).toInt();
    String proto = wordAt(line, 2);
    String keyHex = wordAt(line, 3);
    uint8_t bits = wordAt(line, 4).toInt();
    uint16_t te = wordAt(line, 5).toInt();
    uint16_t repeat = wordAt(line, 6).toInt();
    uint16_t gap = wordAt(line, 7).toInt();
    if (proto != "princeton" && proto != "pt2262" && proto != "came" && proto != "nice_flo") {
      Serial.println("ERR unknown protocol, use TX_RAW");
      return;
    }
    uint64_t key = strtoull(keyHex.c_str(), NULL, 16);
    uint16_t n = buildPrinceton(key, bits, te, txBuf);
    txRaw(hz, txBuf, n, repeat, gap);
    Serial.println("OK SENT");
  } else if (cmd == "IR_TX") {
    String proto = wordAt(line, 1);
    uint8_t addr = wordAt(line, 2).toInt();
    uint8_t code = wordAt(line, 3).toInt();
    uint16_t repeat = wordAt(line, 4).toInt();
    if (proto != "nec" && proto != "samsung") {
      Serial.println("ERR unknown IR protocol, use IR_RAW");
      return;
    }
    uint16_t n = buildNec(addr, code, proto == "samsung", txBuf);
    irCarrier = IR_CARRIER_HZ;
    irSendTimings(txBuf, n, repeat ? repeat : 1);
    Serial.println("OK SENT");
  } else if (cmd == "IR_RAW") {
    irCarrier = (uint32_t)wordAt(line, 1).toInt();
    txRepeat = wordAt(line, 2).toInt();
    txWant = wordAt(line, 3).toInt();
    txCount = 0;
    irRawMode = true;
    txRawMode = false;
    Serial.println("OK READY");
  } else if (cmd == "IR_GO") {
    if (!irRawMode || txCount < txWant) {
      Serial.println("ERR incomplete IR data");
    } else {
      irSendTimings(txBuf, txWant, txRepeat ? txRepeat : 1);
      Serial.println("OK SENT");
    }
    irRawMode = false;
  } else {
    Serial.println("ERR unknown command");
  }
}

void setup() {
  Serial.begin(SERIAL_BAUD);
  ccInit();
  Serial.println("OK KILLSIS-BRIDGE 1");
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      handleLine(lineBuf);
      lineBuf = "";
    } else if (c != '\r') {
      lineBuf += c;
    }
  }
  if (rxActive && rxCount >= RX_MIN_PULSES && rxLast != 0 &&
      micros() - rxLast > RX_GAP_US) {
    noInterrupts();
    sendCaptured();
    interrupts();
  }
}
