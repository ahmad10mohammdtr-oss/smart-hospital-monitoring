"""
arduino_bridge.py - قراءة حرارة المريض من الأردوينو عبر Serial بدون تعطيل حلقة الفيديو.

أخطاء النسخة السابقة التي عولجت هنا:
  1) سرعة الاتصال: البايثون 115200 بينما ملف .ino على 9600 => بيانات مشوهة وتُتجاهل بصمت.
  2) كانت تُقرأ سطر واحد فقط في كل إطار => عند بطء الذكاء الاصطناعي تتراكم القراءات
     وتصل متأخرة. الآن نفرّغ المخزن كله ونأخذ الأحدث.
  3) readline() مع timeout قد يعيد سطراً ناقصاً (مثل "36.") يُفسَّر كرقم خاطئ.
     الآن لا نقبل إلا السطور المنتهية بـ \\n.
  4) القيمة كانت نصاً (str) بلا تحقق من المدى ولا تنعيم، ولا إعادة اتصال.
"""
import math
import time
from collections import deque
from statistics import fmean
import serial
import config

_MAX_BUFFER_BYTES = 256  # حماية من مخزن ينمو بلا نهاية إذا لم يصل \n


class ArduinoBridge:
    def __init__(self, port=config.SERIAL_PORT, baudrate=config.SERIAL_BAUD,
                 valid_range=config.TEMP_VALID_RANGE,
                 window=config.TEMP_SMOOTHING_WINDOW,
                 offset=config.TEMP_OFFSET_C,
                 reconnect_sec=config.SERIAL_RECONNECT_SEC,
                 timeout_sec=config.SENSOR_TIMEOUT_SEC):
        self.port = port
        self.baudrate = baudrate
        self.valid_range = valid_range
        self.offset = offset
        self.reconnect_sec = reconnect_sec
        self.timeout_sec = timeout_sec

        self.arduino = None
        self._buffer = bytearray()
        self._readings = deque(maxlen=window)  # مخزن المتوسط المتحرك
        self._last_value = None
        self._last_data_time = 0.0
        self._last_connect_attempt = 0.0
        self._ready_at = 0.0
        self._flush_pending = False
        self._last_tx = 0.0
        self._connect()

    # ------------------------------------------------------------------
    def _connect(self):
        self._last_connect_attempt = time.time()
        try:
            # timeout=0 => قراءة غير حاجبة إطلاقاً، فلا تتجمد الكاميرا أبداً
            self.arduino = serial.Serial(self.port, self.baudrate, timeout=0, write_timeout=0.1)
            # فتح المنفذ يعيد تشغيل لوحة Uno (إشارة DTR) وتحتاج ~2 ثانية للإقلاع.
            # ننتظر بدون sleep حتى لا نجمّد الفيديو.
            self._ready_at = time.time() + 2.0
            self._flush_pending = True
            self._buffer.clear()
            self._readings.clear()
            print(f"[Arduino] تم الاتصال بالمنفذ {self.port} ({self.baudrate} baud).")
            return True
        except (serial.SerialException, OSError, ValueError) as e:
            self.arduino = None
            print(f"[Arduino] تعذر فتح {self.port}: {e}. سيعمل النظام بدون حرارة.")
            return False

    def _drop_port(self):
        try:
            if self.arduino is not None:
                self.arduino.close()
        except (serial.SerialException, OSError):
            pass
        self.arduino = None

    @staticmethod
    def _parse_line(raw):
        """يحوّل سطراً خاماً إلى float أو None إذا كان تالفاً."""
        try:
            value = float(raw.decode("ascii").strip())
        except (UnicodeDecodeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    # ------------------------------------------------------------------
    def update(self):
        """
        تُستدعى مرة في كل إطار. تعيد آخر قراءة حرارة (متوسط متحرك + معايرة)
        إن وصلت بيانات جديدة صالحة، وإلا None. لا تحجب أبداً.
        """
        now = time.time()

        if self.arduino is None:  # إعادة اتصال دورية
            if now - self._last_connect_attempt >= self.reconnect_sec:
                self._connect()
            return None
        if now < self._ready_at:
            return None
        try:
            if self._flush_pending:  # إهمال ضجيج الإقلاع
                self.arduino.reset_input_buffer()
                self._flush_pending = False
                return None
            waiting = self.arduino.in_waiting
            if waiting:
                self._buffer += self.arduino.read(waiting)
        except (serial.SerialException, OSError) as e:
            print(f"[Arduino] انقطع الاتصال: {e}")
            self._drop_port()
            return None

        if len(self._buffer) > _MAX_BUFFER_BYTES:
            self._buffer.clear()
            return None

        # كل ما قبل آخر \n هو أسطر كاملة؛ الباقي سطر غير مكتمل ننتظر بقيته
        *lines, remainder = self._buffer.split(b"\n")
        self._buffer = bytearray(remainder)

        lo, hi = self.valid_range
        got_new = False
        for raw in lines:
            value = self._parse_line(bytes(raw))
            if value is not None and lo <= value <= hi:
                self._readings.append(value)
                got_new = True
        if not got_new:
            return None

        # المتوسط المتحرك يخفف ضجيج الحساس: sigma_avg = sigma / sqrt(N)
        self._last_value = fmean(self._readings) + self.offset
        self._last_data_time = now
        return self._last_value

    @property
    def temperature(self):
        """آخر قراءة إن كانت حديثة، وإلا None (حتى لا نعرض رقماً قديماً كأنه حالي)."""
        if self._last_value is None:
            return None
        if time.time() - self._last_data_time > self.timeout_sec:
            return None
        return self._last_value

    def status(self):
        if self.arduino is None:
            return "Not Found"
        return "Connected" if self.temperature is not None else "No Data"
    
    def set_alarms(self, mask):
        now = time.time()
        if self.arduino is None or now < self._ready_at or now - self._last_tx < 0.5:
            return
        try:
            self.arduino.write(str(mask).encode())
            self._last_tx = now
        except (serial.SerialException, OSError):
            self._drop_port() 
    def close(self):
        self._drop_port()
