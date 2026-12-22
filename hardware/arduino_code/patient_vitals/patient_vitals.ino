const int TEMP_PIN = A0;
const int NUM_SAMPLES = 20;
const int SAMPLE_DELAY_MS = 5;
const unsigned long SEND_INTERVAL_MS = 500;
const float ADC_VREF = 1.100;   // ضع قيمة AREF المقاسة بالملتيمتر

byte alarms = 0;
unsigned long lastCmd = 0;

void setup() {
  Serial.begin(115200);
  pinMode(8, OUTPUT);    // LED السقوط
  pinMode(9, OUTPUT);    // LED الحمى
  pinMode(10, OUTPUT);   // الطنان
  analogReference(INTERNAL);
  for (int i = 0; i < 5; i++) {
    analogRead(TEMP_PIN);
    delay(10);
  }
}

void loop() {
  // استقبال أوامر الإنذار من البايثون
  while (Serial.available()) {
    char c = Serial.read();
    if (c >= '0' && c <= '7') {
      alarms = c - '0';
      lastCmd = millis();
    }
  }
  if (millis() - lastCmd > 3000) alarms = 0;   // إطفاء عند انقطاع البايثون
  digitalWrite(8, alarms & 1);
  digitalWrite(9, alarms & 2);
  digitalWrite(10, alarms != 0);

  // قراءة الحرارة
  long sum = 0;
  for (int i = 0; i < NUM_SAMPLES; i++) {
    sum += analogRead(TEMP_PIN);
    delay(SAMPLE_DELAY_MS);
  }
  float average = sum / (float)NUM_SAMPLES;
  float voltage = average * (ADC_VREF / 1023.0);
  Serial.println(voltage * 100.0, 1);
  delay(SEND_INTERVAL_MS - (unsigned long)NUM_SAMPLES * SAMPLE_DELAY_MS);
}