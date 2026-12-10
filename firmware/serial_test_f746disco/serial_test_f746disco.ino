// Minimal test: prints a line every 500 ms to the ST-LINK virtual COM port (115200) and blinks LD1.
// Board: Discovery > STM32F746G-DISCOVERY, U(S)ART support: Enabled (generic 'Serial'), USB support: None.
void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
}
void loop() {
  digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
  Serial.println("hello from STM32F746");
  delay(500);
}
