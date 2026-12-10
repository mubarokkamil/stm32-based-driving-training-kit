/*
  Arduino Nano Driving Rig Controller -> Driving Lesson Simulator (PC)
  =====================================================================
  Same serial protocol as the STM32 version, 115200 8N1, one line every 10 ms:
      S,<steer>,<throttle>,<brake>,<clutch>,<gear>,<buttons>\n
      steer -1000..1000, pedals 0..1000 (1000 = floored), gear 9 = no shifter, buttons 0.
  Lines starting with '#' are debug text and are ignored by the PC.

  Wiring (Nano is 5 V; pots: one end 5V, other end GND, wiper to the pin):
      A0 steering pot wiper     A1 throttle wiper
      A2 brake pot wiper        A3 clutch wiper
      D2 calibration jumper (a wire from D2 to GND)
      D13 on-board LED (heartbeat / calibration blink)

  CALIBRATION (min/max saved to EEPROM, survives reset and power-off)
      Method A (jumper):  1. Unplug USB.  2. Connect a wire between D2 and GND.
                          3. Plug USB in.  LED blinks fast = calibrating.
                          4. Move wheel lock to lock, press each pedal fully to the floor
                             and back a few times.
                          5. Release all pedals, centre the wheel.
                          6. Pull the wire out of D2. LED goes solid ~1 s = saved.
      Method B (serial monitor, 115200): send  c  to start, then  e  to finish and save.
      Other serial commands:  r = toggle raw-value printing,  d = dump saved calibration.
  If a pedal moved less than MIN_SPAN counts, calibration is rejected (nothing saved,
  LED blinks 3 times slowly) so a missed pedal cannot ruin the stored values.
*/

#include <Arduino.h>
#include <EEPROM.h>

// ------------------------------------------------------------- tunables
const int   DEADZONE_LOW_PCT  = 3;    // % of pedal travel ignored at the rest end
const int   DEADZONE_HIGH_PCT = 3;    // % ignored at the floored end (so 1000 is reachable)
const int   MIN_SPAN          = 40;   // min ADC counts (of 1023) a pedal must move to accept calibration
const bool  SMOOTH_PEDALS     = true; // light low-pass filter to hide ADC noise on short travel
#define STEERING_FITTED 1   // 1 = 270-degree steering pot on A0. 0 = not connected: send steer 0 (a floating A0 picks up the clutch signal)
#define USE_FIXED_CAL   0   // 1 = ignore EEPROM and always use the built-in defaults below

const uint8_t PIN_STEER = A0, PIN_THR = A1, PIN_BRK = A2, PIN_CLU = A3;
const uint8_t PIN_CAL = 2, PIN_LED = LED_BUILTIN;

// ------------------------------------------------------------- calibration
struct Cal {
  uint16_t magic;
  int16_t steerMin, steerMid, steerMax;
  int16_t thrRest, thrFull, brkRest, brkFull, cluRest, cluFull;
};
const uint16_t CAL_MAGIC = 0xD5A2;
Cal cal;

void defaultCal() {
  // pedals measured on the real rig (10-bit, 5 V): throttle 298..491, brake 294..468, clutch 245..372
  // rest = low end, full = high end. If a pedal reads backwards, swap its two numbers.
  cal = {CAL_MAGIC, 0, 512, 1023, 298, 491, 294, 468, 245, 372};
}
void loadCal() {
  EEPROM.get(0, cal);
  if (USE_FIXED_CAL || cal.magic != CAL_MAGIC) defaultCal();
}
void saveCal() { EEPROM.put(0, cal); }   // put() only writes bytes that changed

void dumpCal() {
  Serial.print(F("# cal steer ")); Serial.print(cal.steerMin); Serial.print('/'); Serial.print(cal.steerMid); Serial.print('/'); Serial.print(cal.steerMax);
  Serial.print(F(" thr ")); Serial.print(cal.thrRest); Serial.print("->"); Serial.print(cal.thrFull);
  Serial.print(F(" brk ")); Serial.print(cal.brkRest); Serial.print("->"); Serial.print(cal.brkFull);
  Serial.print(F(" clu ")); Serial.print(cal.cluRest); Serial.print("->"); Serial.println(cal.cluFull);
}

// ------------------------------------------------------------- helpers
long clampL(long v, long lo, long hi) { return v < lo ? lo : (v > hi ? hi : v); }

int readAvg(uint8_t pin) {            // 8 samples, averaged
  int sum = 0;
  for (uint8_t i = 0; i < 8; i++) sum += analogRead(pin);
  return sum >> 3;
}

// rest..full -> 0..1000, works whichever way the pot turns, with end deadzones
int mapPedal(int raw, int rest, int full) {
  if (full == rest) return 0;
  long v = (long)(raw - rest) * 1000L / (full - rest);      // 0..1000 over the real travel
  long lo = DEADZONE_LOW_PCT * 10L, hi = 1000L - DEADZONE_HIGH_PCT * 10L;
  if (v <= lo) return 0;
  if (v >= hi) return 1000;
  return (int)((v - lo) * 1000L / (hi - lo));              // rescale so output is smooth 0..1000
}

int mapSteer(int raw) {               // centre stays exactly 0
  long v;
  if (raw >= cal.steerMid) v = (long)(raw - cal.steerMid) * 1000L / max(1, cal.steerMax - cal.steerMid);
  else                     v = -(long)(cal.steerMid - raw) * 1000L / max(1, cal.steerMid - cal.steerMin);
  return (int)clampL(v, -1000, 1000);
}

// ------------------------------------------------------------- calibration routine
bool rawPrint = false;

void blinkError() {
  for (int i = 0; i < 3; i++) { digitalWrite(PIN_LED, HIGH); delay(400); digitalWrite(PIN_LED, LOW); delay(400); }
}

// returns true when calibration was saved. endBySerial: finish on 'e' instead of jumper removal
void runCalibration(bool viaJumper) {
  Serial.println(F("# CALIBRATION: move wheel lock-to-lock, floor every pedal, then release all, centre wheel and finish"));
  int sLo = 1023, sHi = 0;
  int p[3], lo[3], hi[3];
  const uint8_t pins[3] = {PIN_THR, PIN_BRK, PIN_CLU};
  for (int i = 0; i < 3; i++) { p[i] = readAvg(pins[i]); lo[i] = hi[i] = p[i]; }
  uint32_t blink = 0, lastMsg = 0;
  while (true) {
    int s = readAvg(PIN_STEER);
    sLo = min(sLo, s); sHi = max(sHi, s);
    for (int i = 0; i < 3; i++) { int v = readAvg(pins[i]); lo[i] = min(lo[i], v); hi[i] = max(hi[i], v); }
    if (millis() - blink > 80) { blink = millis(); digitalWrite(PIN_LED, !digitalRead(PIN_LED)); }
    if (millis() - lastMsg > 500) {
      lastMsg = millis();
      Serial.print(F("# steer ")); Serial.print(sLo); Serial.print(".."); Serial.print(sHi);
      Serial.print(F(" thr ")); Serial.print(lo[0]); Serial.print(".."); Serial.print(hi[0]);
      Serial.print(F(" brk ")); Serial.print(lo[1]); Serial.print(".."); Serial.print(hi[1]);
      Serial.print(F(" clu ")); Serial.print(lo[2]); Serial.print(".."); Serial.println(hi[2]);
    }
    if (viaJumper) { if (digitalRead(PIN_CAL) == HIGH) { delay(50); if (digitalRead(PIN_CAL) == HIGH) break; } }
    if (Serial.available()) { char c = Serial.read(); if (c == 'e') break; }
  }
  // pedals released, wheel centred right now
  int rest[3];
  for (int i = 0; i < 3; i++) rest[i] = readAvg(pins[i]);
  int sMid = readAvg(PIN_STEER);

  bool ok = (STEERING_FITTED == 0) || ((sHi - sLo) >= MIN_SPAN);   // steering ignored while not fitted
  const char *names[3] = {"throttle", "brake", "clutch"};
  int full[3];
  for (int i = 0; i < 3; i++) {
    full[i] = (abs(hi[i] - rest[i]) > abs(lo[i] - rest[i])) ? hi[i] : lo[i];   // end farthest from rest
    if (abs(full[i] - rest[i]) < MIN_SPAN) {
      ok = false;
      Serial.print(F("# REJECTED: ")); Serial.print(names[i]); Serial.print(F(" moved only ")); Serial.print(abs(full[i] - rest[i])); Serial.println(F(" counts"));
    }
  }
  if (!ok) { Serial.println(F("# calibration NOT saved (steering or a pedal did not move enough). Try again.")); blinkError(); return; }
  cal.magic = CAL_MAGIC;
  if (STEERING_FITTED) { cal.steerMin = sLo; cal.steerMax = sHi; cal.steerMid = sMid; }
  cal.thrRest = rest[0]; cal.thrFull = full[0];
  cal.brkRest = rest[1]; cal.brkFull = full[1];
  cal.cluRest = rest[2]; cal.cluFull = full[2];
  saveCal();
  Serial.println(F("# calibration saved"));
  dumpCal();
  digitalWrite(PIN_LED, HIGH); delay(1000);
}

// ------------------------------------------------------------- setup / loop
void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_CAL, INPUT_PULLUP);
  loadCal();
  delay(300);
  Serial.println(F("# Arduino Nano driving rig ready"));
  dumpCal();
  if (digitalRead(PIN_CAL) == LOW) runCalibration(true);
}

void loop() {
  static uint32_t next = 0;
  static float fT = 0, fB = 0, fC = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == 'c') runCalibration(false);
    else if (c == 'r') rawPrint = !rawPrint;
    else if (c == 'd') dumpCal();
  }
  uint32_t now = millis();
  if ((int32_t)(now - next) < 0) return;
  next = now + 10;                                   // 100 Hz

  int rs = readAvg(PIN_STEER), rt = readAvg(PIN_THR), rb = readAvg(PIN_BRK), rc = readAvg(PIN_CLU);
  int steer = STEERING_FITTED ? mapSteer(rs) : 0;
  int thr = mapPedal(rt, cal.thrRest, cal.thrFull);
  int brk = mapPedal(rb, cal.brkRest, cal.brkFull);
  int clu = mapPedal(rc, cal.cluRest, cal.cluFull);
  if (SMOOTH_PEDALS) {                               // 50 % old + 50 % new
    fT = 0.5f * fT + 0.5f * thr; fB = 0.5f * fB + 0.5f * brk; fC = 0.5f * fC + 0.5f * clu;
    thr = (int)(fT + 0.5f); brk = (int)(fB + 0.5f); clu = (int)(fC + 0.5f);
  }
  char line[48];
  snprintf(line, sizeof(line), "S,%d,%d,%d,%d,9,0\n", steer, thr, brk, clu);
  Serial.print(line);
  if (rawPrint && (now / 10) % 25 == 0) {
    Serial.print(F("# raw s=")); Serial.print(rs); Serial.print(F(" t=")); Serial.print(rt);
    Serial.print(F(" b=")); Serial.print(rb); Serial.print(F(" c=")); Serial.println(rc);
  }
  digitalWrite(PIN_LED, (now / 500) % 2);            // heartbeat
}
