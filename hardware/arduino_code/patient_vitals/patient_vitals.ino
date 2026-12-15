// LM35: خرج 10 mV لكل درجة مئوية.
// التحسينات: مرجع جهد داخلي 1.1V (دقة 0.107 C بدل 0.49 C مع 5V)، ومتوسط 20 قراءة لتقليل الضوضاء.
// تنبيه: يُحمَّل على Arduino Uno/Nano (ATmega328). على Mega استبدل INTERNAL بـ INTERNAL1V1.

const int TEMP_PIN = A0;
const int NUM_SAMPLES = 20;
const int SAMPLE_DELAY_MS = 5;
const unsigned long SEND_INTERVAL_MS = 500;

void setup() {
  Serial.begin(9600);          // يجب أن يطابق SERIAL_BAUD في config.py
  analogReference(INTERNAL);   // 1.1V: لا تُدخل أبداً أكثر من 1.1V على A0
  // أول قراءات بعد تبديل المرجع غير دقيقة، نتجاهلها
  for (int i = 0; i < 5; i++) {
    analogRead(TEMP_PIN);
    delay(10);
  }
}

void loop() {
  long sum = 0;
  for (int i = 0; i < NUM_SAMPLES; i++) {
    sum += analogRead(TEMP_PIN);
    delay(SAMPLE_DELAY_MS);
  }
  float average = sum / (float)NUM_SAMPLES;

  // V = ADC * Vref / 1023  ثم  T = V * 100 (لأن 10 mV لكل درجة)
  float voltage = average * (1.1 / 1023.0);
  float temperatureC = voltage * 100.0;

  Serial.println(temperatureC, 1);  // خانة عشرية واحدة، مثل 36.5
  delay(SEND_INTERVAL_MS - (unsigned long)NUM_SAMPLES * SAMPLE_DELAY_MS);
}
