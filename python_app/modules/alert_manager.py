"""
alert_manager.py - إدارة التنبيهات (سقوط، حمى، استغاثة صوتية) + مراقب الحرارة.

المبادئ:
  - Cooldown لكل نوع تنبيه ولكل مريض (النسخة السابقة كانت تستخدم مؤقتاً واحداً عاماً،
    فسقوط مريض ثانٍ خلال 5 ثوان كان يُبتلع بلا تسجيل).
  - الصوت واللقطة في خيوط منفصلة حتى لا تتجمد الكاميرا.
  - التسجيل في قاعدة البيانات المشتركة دائماً، حتى لو فشل حفظ الصورة.
"""
import datetime
import threading
import time

import cv2

import config

try:
    import winsound  # ويندوز فقط
except ImportError:  # pragma: no cover
    winsound = None


class TemperatureMonitor:
    """
    مراقب حمى بعتبتين (Hysteresis) وتأكيد بعدد قراءات متتالية (Debounce):
      تفعيل: temp >= FEVER_ON_C لعدد FEVER_CONFIRM_READINGS قراءة متتالية
      إلغاء: temp <= FEVER_OFF_C
    بين العتبتين (37.6 .. 38.0) تبقى الحالة كما هي، فلا يتذبذب التنبيه عند 38.0.
    """

    def __init__(self):
        self.fever = False
        self._count = 0
        self.sos_until = 0.0

    def update(self, temp_c):
        """تُستدعى فقط عند وصول قراءة جديدة. تعيد 'FEVER_ON' أو 'FEVER_OFF' أو None."""
        if temp_c is None:
            return None
        if not self.fever:
            self._count = self._count + 1 if temp_c >= config.FEVER_ON_C else 0
            if self._count >= config.FEVER_CONFIRM_READINGS:
                self.fever = True
                return "FEVER_ON"
        elif temp_c <= config.FEVER_OFF_C:
            self.fever = False
            self._count = 0
            return "FEVER_OFF"
        return None


class AlertManager:
    def __init__(self, db):
        self.db = db
        self._last_alert = {}
        self.sos_until = 0.0  # (النوع, المعرّف) -> وقت آخر تنبيه
        try:
            config.SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"[Alerts] تعذر إنشاء مجلد اللقطات: {e}")

    # ------------------------------------------------------------------
    def _cooldown_ok(self, key, cooldown_sec):
        now = time.time()
        if now - self._last_alert.get(key, 0.0) < cooldown_sec:
            return False
        self._last_alert[key] = now
        return True

    def _beep_async(self, freq_hz, duration_ms, times=1):
        if winsound is None:
            return

        def _run():
            for _ in range(times):
                try:
                    winsound.Beep(freq_hz, duration_ms)
                except RuntimeError:
                    break

        threading.Thread(target=_run, daemon=True).start()

    def _save_snapshot(self, frame, track_id):
        """يحفظ اللقطة ويعيد مسارها أو None. يستخدم imencode لأن cv2.imwrite يفشل بصمت
        مع المسارات التي تحتوي حروفاً عربية في ويندوز."""
        try:
            stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            path = config.SNAPSHOT_DIR / f"Fall_Patient_{track_id}_{stamp}.jpg"
            ok, buf = cv2.imencode(".jpg", frame)
            if not ok:
                return None
            buf.tofile(str(path))
            return str(path)
        except Exception as e:
            print(f"[Alerts] خطأ في حفظ اللقطة: {e}")
            return None

    def _snapshot_and_log(self, track_id, frame):
        path = self._save_snapshot(frame, track_id)
        self.db.log_alert(track_id, "FALL ALERT", path)

    # ------------------------------------------------------------------
    def trigger_fall(self, track_id, frame):
        if not self._cooldown_ok(("fall", track_id), config.FALL_ALERT_COOLDOWN_SEC):
            return False
        print(f"[تنبيه حرج] سقوط المريض رقم {track_id}!")
        self._beep_async(1500, 1000, 1)
        # frame.copy(): الخيط يعمل لاحقاً والإطار الأصلي سيتغير في الحلقة التالية
        threading.Thread(target=self._snapshot_and_log,
                         args=(track_id, frame.copy()), daemon=True).start()
        return True
    
    def trigger_sensor_lost(self):
        print("[تنبيه] انقطاع حساس الحرارة!")
        self._beep_async(700, 500, 2)
        self.db.log_alert(None, "SENSOR_LOST", None)

    def trigger_fever(self, temp_c):
        if not self._cooldown_ok(("fever", 0), config.FEVER_ALERT_COOLDOWN_SEC):
            return False
        print(f"[تنبيه] حمى: {temp_c:.1f}C")
        self._beep_async(1000, 300, 3)
        self.db.log_alert(None, f"FEVER ALERT ({temp_c:.1f}C)", None)
        return True

    def trigger_voice(self, text):
        if not self._cooldown_ok(("voice", 0), config.VOICE_ALERT_COOLDOWN_SEC):
            return False
        # track_id = 0 يعني تنبيه صوتي للغرفة وليس مريضاً متتبَّعاً بالكاميرا
        self.sos_until = time.time() + 10
        self.db.log_alert(0, f"VOICE SOS ({text})", None)
        self._beep_async(1500, 1000, 1)
        return True
