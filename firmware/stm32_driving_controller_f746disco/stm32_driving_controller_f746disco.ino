/*
  STM32 Driving Rig Controller  ->  Driving Lesson Simulator (PC)
  ================================================================
  Board : ST STM32F746G-DISCO (32F746GDISCOVERY), Arduino IDE version
  IDE   : Arduino IDE 2 + "STM32 MCU based boards" core (STM32duino)
          Tools > Board              : STM32 MCU based boards > Discovery
          Tools > Board part number  : STM32F746G-DISCOVERY
          Tools > U(S)ART support    : Enabled (generic 'Serial')
          Tools > USB support        : None
          Tools > Upload method      : Mass Storage   (or STM32CubeProgrammer (SWD))
          Plug the USB cable into the "USB ST-LINK" socket (CN14), then click Upload.

  Sends one line every 10 ms (100 Hz) over the ST-LINK virtual COM port
  (USART1, PA9 TX / PB7 RX, 115200 baud 8N1). Same protocol as before:
      S,<steer>,<throttle>,<brake>,<clutch>,<gear>,<buttons>\n
      steer   -1000..1000   throttle/brake/clutch 0..1000 (1000 = floored)
      gear    -1=R, 0=N, 1..5, 9=no shifter fitted
      buttons bit0 ignition, bit1 left ind, bit2 right ind, bit3 horn,
              bit4 handbrake, bit5 aux/seatbelt
  Lines starting with '#' are debug text and are ignored by the PC.

  Wiring (Arduino header on the back of the board; 3.3 V ONLY, NEVER 5 V into A0..A5):
      A0 (PA0)   steering pot wiper (10-turn 10k, ends to 3V3 and GND)
      A1 (PF10)  throttle pot wiper
      A2 (PF9)   brake pot wiper
      A3 (PF8)   clutch pot wiper
      A4 (PF7)   shifter joystick X  (KY-023 powered from 3V3)
      A5 (PF6)   shifter joystick Y
      D2 (PG6)   ignition button (momentary)
      D3 (PB4)   left indicator switch (toggle)
      D4 (PG7)   right indicator switch (toggle)
      D5 (PI0)   horn button (momentary)
      D6 (PH6)   handbrake switch (toggle)
      D7 (PI3)   aux / seatbelt switch (toggle)
           all switches: one leg to the pin, other leg to GND (internal pull-ups)
      D15 (PB8) SCL / D14 (PB9) SDA   optional MPU6050 (VCC 3V3, GND)
      LD1 green LED (PI1, also D13) = heartbeat
      Don't use D0/D1 (they are USART6) or D13 (the LED).

  Calibration (first run, or whenever the readings look wrong):
      1. Hold the IGNITION button while pressing the black RESET button.
         The green LED LD1 blinks fast.
      2. Turn the wheel lock to lock, press each pedal to the floor, and
         move the gear lever into every corner of the H.
      3. Let go of all pedals, centre the wheel, put the lever in neutral.
      4. Press IGNITION once. Values are saved to flash (takes about 2 s).
*/

#include <Arduino.h>
#include <EEPROM.h>
#include <Wire.h>

// ---------------------------------------------------------------- options
#define STEERING_USE_MPU6050  0   // 1 = steering angle from an MPU6050 on the wheel
#define SHIFTER_FITTED        1   // 0 = no joystick shifter, send gear 9 (PC keyboard picks gears)
#define MPU_LOCK_DEG          150.0f  // MPU mode: wheel angle that means full lock
#define STEERING_FITTED       1   // 1 = 270-degree steering pot on A0. 0 = not connected: send steer 0 (a floating A0 picks up the clutch signal)
#define USE_FIXED_CAL         1   // 1 = ignore flash and always use the built-in defaults (the Nano-measured numbers below)
#define ENABLE_CAL_ROUTINE    0   // 1 = holding IGNITION at reset starts the calibration routine (needs USE_FIXED_CAL 0 to keep the result)
#define DEBUG_RAW             1   // 1 = also print '# raw s= t= b= c=' (raw 0..4095 counts) twice a second; the PC ignores these lines
#define DEADZONE_LOW_PCT      3   // % of pedal travel ignored at the rest end
#define DEADZONE_HIGH_PCT     3   // % ignored at the floored end (so 1000 is reachable)
#define MIN_SPAN              160 // min ADC counts (of 4095) a pedal must move to accept a calibration

const uint32_t PIN_STEER = A0, PIN_THR = A1, PIN_BRK = A2, PIN_CLU = A3;
const uint32_t PIN_SHX = A4, PIN_SHY = A5;
const uint32_t PIN_IGN = D2, PIN_LEFT = D3, PIN_RIGHT = D4, PIN_HORN = D5;
const uint32_t PIN_HANDBRAKE = D6, PIN_AUX = D7, PIN_LED = LED_BUILTIN;

// ------------------------------------------------------------ calibration
struct Cal {
  uint32_t magic;
  int16_t steerMin, steerMid, steerMax;
  int16_t thrRest, thrFull, brkRest, brkFull, cluRest, cluFull;
  int16_t shxMin, shxMid, shxMax, shyMin, shyMid, shyMax;
};
const uint32_t CAL_MAGIC = 0xD51A0001;
Cal cal;

void defaultCal() {
  // Pedals measured on the Nano (10-bit, 5 V): thr 298..491, brk 294..468, clu 245..372.
  // Same pot fraction on 3V3 / 12-bit = Nano value x 4 (4095/1023):
  //   thr 1192..1964, brk 1176..1872, clu 980..1488.  rest = low end, full = high end;
  //   swap a pedal's two numbers if it reads backwards.
  // Steering measured on the rig: with limits 3778/3936/4095 the steer ran -280..+1000, i.e. raw about 3892..4095
  // (the top end is at the ADC limit, so it may clip slightly).
  // Centre = midpoint. If left/right feel swapped, swap the first and third numbers' roles (negate in sim) or flip the pot legs.
  cal = {CAL_MAGIC, 3892, 3994, 4095, 1192, 1964, 1176, 1872, 980, 1488,
         100, 2048, 4000, 100, 2048, 4000};
}

// The F746's emulated EEPROM lives in one 256 KB flash sector. EEPROM.put()
// would erase that sector once per byte (very slow), so use the buffered API:
// copy flash to RAM, change the bytes, then write the sector once.
void loadCal() {
  eeprom_buffer_fill();
  uint8_t *p = (uint8_t *)&cal;
  for (size_t i = 0; i < sizeof(cal); i++) p[i] = eeprom_buffered_read_byte(i);
}
void saveCal() {
  eeprom_buffer_fill();
  const uint8_t *p = (const uint8_t *)&cal;
  for (size_t i = 0; i < sizeof(cal); i++) eeprom_buffered_write_byte(i, p[i]);
  eeprom_buffer_flush();
}

long clampL(long v, long lo, long hi) { return v < lo ? lo : (v > hi ? hi : v); }

// read an ADC pin a few times and average (pots are noisy)
int readAvg(uint32_t pin) {
  long sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(pin);
  return sum / 8;
}

// pedal: rest..full -> 0..1000 (works whichever way the pot turns)
int mapPedal(int raw, int rest, int full) {
  if (full == rest) return 0;
  long v = (long)(raw - rest) * 1000L / (full - rest);       // 0..1000 over the real travel
  long lo = DEADZONE_LOW_PCT * 10L, hi = 1000L - DEADZONE_HIGH_PCT * 10L;
  if (v <= lo) return 0;
  if (v >= hi) return 1000;
  return (int)((v - lo) * 1000L / (hi - lo));                // rescale so output is smooth 0..1000
}

// steering: piecewise so the centre stays exactly 0
int mapSteer(int raw) {
  long v;
  if (raw >= cal.steerMid) v = (long)(raw - cal.steerMid) * 1000L / max(1, cal.steerMax - cal.steerMid);
  else                     v = -(long)(cal.steerMid - raw) * 1000L / max(1, cal.steerMid - cal.steerMin);
  return clampL(v, -1000, 1000);
}

// axis -> -1000..1000 around its centre (for the shifter)
int mapAxis(int raw, int mn, int mid, int mx) {
  long v;
  if (raw >= mid) v = (long)(raw - mid) * 1000L / max(1, mx - mid);
  else            v = -(long)(mid - raw) * 1000L / max(1, mid - mn);
  return clampL(v, -1000, 1000);
}

// ---------------------------------------------------------------- shifter
// H pattern:   1   3   5
//              |---N---|
//              2   4   R
int gear = 0;
int shifterGear() {
#if SHIFTER_FITTED
  int x = mapAxis(readAvg(PIN_SHX), cal.shxMin, cal.shxMid, cal.shxMax);
  int y = mapAxis(readAvg(PIN_SHY), cal.shyMin, cal.shyMid, cal.shyMax);
  // hysteresis: engage past 80 % of travel, drop out below 60 %
  if (gear != 0) {
    if (abs(y) < 600) gear = 0;
    return gear;
  }
  if (abs(y) > 800) {
    int col = (x < -400) ? 0 : (x > 400) ? 2 : 1;   // left / middle / right column
    bool fwd = y > 0;   // swap if your joystick is mounted the other way
    const int table[3][2] = {{2, 1}, {4, 3}, {-1, 5}};
    gear = table[col][fwd ? 1 : 0];
  }
  return gear;
#else
  return 9;
#endif
}

// ------------------------------------------------------- optional MPU6050
#if STEERING_USE_MPU6050
float mpuAngle = 0;
uint32_t mpuLast = 0;
void mpuInit() {
  Wire.setSCL(PB8); Wire.setSDA(PB9);      // Arduino header D15 / D14
  Wire.begin();
  Wire.beginTransmission(0x68); Wire.write(0x6B); Wire.write(0); Wire.endTransmission();   // wake
  Wire.beginTransmission(0x68); Wire.write(0x1B); Wire.write(0x08); Wire.endTransmission(); // gyro +-500 dps
  mpuLast = micros();
}
int16_t rd16() { int hi = Wire.read(); int lo = Wire.read(); return (int16_t)((hi << 8) | lo); }
// Mount the board flat on the wheel's spoke plate. Because the wheel stands
// up, gravity gives an absolute angle (atan2) and the gyro smooths it.
float mpuRead() {
  Wire.beginTransmission(0x68); Wire.write(0x3B); Wire.endTransmission(false);
  Wire.requestFrom(0x68, 14);
  int16_t ax = rd16(), ay = rd16(); rd16(); rd16(); rd16(); rd16(); int16_t gz = rd16();
  uint32_t now = micros();
  float dt = (now - mpuLast) * 1e-6f; mpuLast = now;
  float accAngle = atan2f((float)ax, (float)ay) * 57.2958f;
  float gyroRate = gz / 65.5f;                         // deg/s at +-500 dps
  mpuAngle = 0.96f * (mpuAngle + gyroRate * dt) + 0.04f * accAngle;   // complementary filter
  return mpuAngle;
}
#endif

int readSteerRaw() {
#if STEERING_USE_MPU6050
  // map +-MPU_LOCK_DEG to the same 0..4095 range as the pot, centre 2048
  return clampL(2048 + (long)(mpuRead() / MPU_LOCK_DEG * 2047), 0, 4095);
#else
  return readAvg(PIN_STEER);
#endif
}

bool pressed(uint32_t pin) { return digitalRead(pin) == LOW; }

// ------------------------------------------------------------ calibration
void runCalibration() {
  Serial.println("# CALIBRATION: move every axis to both ends, then release pedals, centre wheel, lever in N, press IGNITION");
  int sMin = 4095, sMax = 0, xMin = 4095, xMax = 0, yMin = 4095, yMax = 0;
  int t0 = readAvg(PIN_THR), b0 = readAvg(PIN_BRK), c0 = readAvg(PIN_CLU);
  int tLo = t0, tHi = t0, bLo = b0, bHi = b0, cLo = c0, cHi = c0;
  while (pressed(PIN_IGN)) delay(10);           // wait for the button to be released
  delay(50);                                    // let the button stop bouncing
  uint32_t blink = 0, lastMsg = 0;
  while (!pressed(PIN_IGN)) {
    int s = readSteerRaw(), x = readAvg(PIN_SHX), y = readAvg(PIN_SHY);
    int t = readAvg(PIN_THR), b = readAvg(PIN_BRK), c = readAvg(PIN_CLU);
    sMin = min(sMin, s); sMax = max(sMax, s);
    xMin = min(xMin, x); xMax = max(xMax, x); yMin = min(yMin, y); yMax = max(yMax, y);
    tLo = min(tLo, t); tHi = max(tHi, t); bLo = min(bLo, b); bHi = max(bHi, b); cLo = min(cLo, c); cHi = max(cHi, c);
    if (millis() - blink > 80) { blink = millis(); digitalWrite(PIN_LED, !digitalRead(PIN_LED)); }
    if (millis() - lastMsg > 500) {
      lastMsg = millis();
      Serial.print("# cal steer "); Serial.print(sMin); Serial.print(".."); Serial.print(sMax);
      Serial.print(" thr "); Serial.print(tLo); Serial.print(".."); Serial.print(tHi);
      Serial.print(" brk "); Serial.print(bLo); Serial.print(".."); Serial.print(bHi);
      Serial.print(" clu "); Serial.print(cLo); Serial.print(".."); Serial.println(cHi);
    }
    delay(5);
  }
  // now: pedals released, wheel centred, lever in neutral
  int tr = readAvg(PIN_THR), br = readAvg(PIN_BRK), cr = readAvg(PIN_CLU);
  cal.magic = CAL_MAGIC;
  if (abs(tHi - tLo) < MIN_SPAN || abs(bHi - bLo) < MIN_SPAN || abs(cHi - cLo) < MIN_SPAN) {
    Serial.println("# calibration NOT saved: a pedal moved too little. Press every pedal fully and try again.");
    digitalWrite(PIN_LED, HIGH);
    while (pressed(PIN_IGN)) delay(10);
    return;
  }
  if (STEERING_FITTED) { cal.steerMin = sMin; cal.steerMax = sMax; cal.steerMid = readSteerRaw(); }
  cal.thrRest = tr; cal.thrFull = (abs(tHi - tr) > abs(tLo - tr)) ? tHi : tLo;
  cal.brkRest = br; cal.brkFull = (abs(bHi - br) > abs(bLo - br)) ? bHi : bLo;
  cal.cluRest = cr; cal.cluFull = (abs(cHi - cr) > abs(cLo - cr)) ? cHi : cLo;
  cal.shxMin = xMin; cal.shxMax = xMax; cal.shxMid = readAvg(PIN_SHX);
  cal.shyMin = yMin; cal.shyMax = yMax; cal.shyMid = readAvg(PIN_SHY);
  Serial.println("# saving calibration...");
  digitalWrite(PIN_LED, HIGH);
  saveCal();
  Serial.println("# calibration saved");
  while (pressed(PIN_IGN)) delay(10);
}

// ------------------------------------------------------------------ setup
void setup() {
  Serial.begin(115200);              // ST-LINK virtual COM port: 115200 8N1 (a real UART here)
  analogReadResolution(12);
  pinMode(PIN_LED, OUTPUT);
  for (uint32_t p : {PIN_IGN, PIN_LEFT, PIN_RIGHT, PIN_HORN, PIN_HANDBRAKE, PIN_AUX}) pinMode(p, INPUT_PULLUP);
#if STEERING_USE_MPU6050
  mpuInit();
#endif
  loadCal();
  if (USE_FIXED_CAL || cal.magic != CAL_MAGIC) defaultCal();
  delay(300);
  Serial.println("# STM32F746G-DISCO driving rig ready (fixed calibration)");
#if ENABLE_CAL_ROUTINE
  if (pressed(PIN_IGN)) runCalibration();
#endif
}

// ------------------------------------------------------------------- loop
void loop() {
  static uint32_t next = 0;
  uint32_t now = millis();
  if ((int32_t)(now - next) < 0) return;
  next = now + 10;                   // 100 Hz

  int steer = STEERING_FITTED ? mapSteer(readSteerRaw()) : 0;
  int thr = mapPedal(readAvg(PIN_THR), cal.thrRest, cal.thrFull);
  int brk = mapPedal(readAvg(PIN_BRK), cal.brkRest, cal.brkFull);
  int clu = mapPedal(readAvg(PIN_CLU), cal.cluRest, cal.cluFull);
  static float fT = 0, fB = 0, fC = 0;               // light smoothing (50 % old, 50 % new)
  fT = 0.5f * fT + 0.5f * thr; fB = 0.5f * fB + 0.5f * brk; fC = 0.5f * fC + 0.5f * clu;
  thr = (int)(fT + 0.5f); brk = (int)(fB + 0.5f); clu = (int)(fC + 0.5f);
  int g = shifterGear();
  int buttons = (pressed(PIN_IGN) << 0) | (pressed(PIN_LEFT) << 1) | (pressed(PIN_RIGHT) << 2) |
                (pressed(PIN_HORN) << 3) | (pressed(PIN_HANDBRAKE) << 4) | (pressed(PIN_AUX) << 5);

  char line[64];
  snprintf(line, sizeof(line), "S,%d,%d,%d,%d,%d,%d\n", steer, thr, brk, clu, g, buttons);
  Serial.print(line);

#if DEBUG_RAW
  if ((now / 10) % 50 == 0) {
    Serial.print("# raw s="); Serial.print(readSteerRaw()); Serial.print(" t="); Serial.print(readAvg(PIN_THR));
    Serial.print(" b="); Serial.print(readAvg(PIN_BRK)); Serial.print(" c="); Serial.println(readAvg(PIN_CLU));
  }
#endif
  digitalWrite(PIN_LED, (now / 500) % 2);   // heartbeat
}
