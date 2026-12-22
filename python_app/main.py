"""
main.py - الحلقة الرئيسية: كاميرا -> حرارة -> رؤية -> تنبيهات -> عرض.
شغّل من أي مجلد:  python main.py   (كل المسارات مطلقة عبر config.py)
"""
import datetime
import time
import cv2
import config
from modules.alert_manager import AlertManager, TemperatureMonitor
from modules.arduino_bridge import ArduinoBridge
from modules.database_manager import DatabaseManager
from modules.roi_manager import ROIManager
from modules.vision_analyzer import VisionAnalyzer
from modules.voice_alerts import VoiceAlertSystem

WINDOW_NAME = "Smart Patient Monitor"


def open_camera(preferred_index):
    """يجرّب الكاميرا المطلوبة ثم الكاميرا 0، ويعيد None إن فشلتا."""
    for index in dict.fromkeys((preferred_index, 0)):
        cap = cv2.VideoCapture(index)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)
            print(f"[Camera] تم فتح الكاميرا رقم {index}")
            return cap
        cap.release()
    return None


def draw_dashboard(frame, text, fever_active):
    """شريط المعلومات العلوي بعرض يتناسب مع النص (لا يُقصّ كما كان بعرض ثابت 850)."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    (text_w, _), _ = cv2.getTextSize(text, font, 0.7, 2)
    background = (0, 0, 160) if fever_active else (0, 0, 0)
    cv2.rectangle(frame, (10, 10), (30 + text_w, 60), background, -1)
    cv2.putText(frame, text, (20, 45), font, 0.7, (255, 255, 255), 2)


def main():
    db = DatabaseManager()
    alerts = AlertManager(db)
    temp_monitor = TemperatureMonitor()
    arduino = ArduinoBridge()
    voice = VoiceAlertSystem(alerts)
    vision = VisionAnalyzer()

    cv2.namedWindow(WINDOW_NAME)  # يجب إنشاء النافذة قبل ربط الماوس بها
    roi = ROIManager(WINDOW_NAME)

    cap = open_camera(config.CAMERA_INDEX)
    if cap is None:
        print("[Camera] فشل فتح أي كاميرا.")
        return

    fps, prev_time, last_vitals_log = 0.0, 0.0, 0.0
    mask, fall_until = 0, 0.0
    print("النظام يعمل: اسحب بالماوس لرسم المنطقة، 's' تثبيت/تعديل، 'c' مسح، 'q' خروج.")
    start, sensor_lost = time.time(), False
    try:
        while True:
            ok, frame = cap.read() if cap else (False, None)
            if not ok:
                print("[Camera] انقطاع، إعادة المحاولة...")
                if cap:
                    cap.release()
                arduino.set_alarms(mask)
                time.sleep(1)
                cap = open_camera(config.CAMERA_INDEX)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

                continue
            frame = cv2.flip(frame, 1)
            roi.set_frame_size(frame.shape[1], frame.shape[0])
            roi.reload_if_changed()
            now = time.time()
            if prev_time > 0:
                fps = 0.9 * fps + 0.1 * (1.0 / max(now - prev_time, 1e-6))  # تنعيم أسّي
            prev_time = now

            # 1) الحرارة (غير حاجبة) + مراقب الحمى
            new_temp = arduino.update()
            if new_temp is not None:
                event = temp_monitor.update(new_temp)
                if event == "FEVER_ON":
                    alerts.trigger_fever(new_temp)
            temp = arduino.temperature
            temp_text = f"{temp:.1f}C" if temp is not None else "--"
            lost = temp is None and now - start > 15
            if lost and not sensor_lost:
                alerts.trigger_sensor_lost()
            sensor_lost = lost
            if temp_monitor.fever and temp is not None:
                alerts.trigger_fever(temp)
            # 2) الرؤية. أثناء سحب الماوس نوقف الاستدلال لتصبح الواجهة سلسة.
            patients = []
            if roi.drawing:
                annotated = frame
            else:
                annotated, patients = vision.process_frame(
                    frame, roi.get_monitoring_box(), temp_text)

            # 3) رسم المنطقة (على كل إطار بمعدل الكاميرا)
            roi.draw_roi(annotated)

            # 4) التنبيهات (بعد الرسم لتظهر المنطقة والمربعات في اللقطة)
            for p in patients:
                if p["state"] == "CONFIRMED":
                    fall_until = now + 10
                    alerts.trigger_fall(p["track_id"], annotated)
            mask = (now < fall_until) + 2 * temp_monitor.fever + 4 * (now < alerts.sos_until)
            arduino.set_alarms(mask)

            # 5) تسجيل المؤشرات الحيوية دورياً (وليس كل إطار)
            if now - last_vitals_log >= config.VITALS_LOG_INTERVAL_SEC:
                if temp is not None:
                    db.log_vital(None, temp, None, config.BED_ID)

                for p in patients:
                    db.log_vital(p["track_id"], None, p["posture"], config.BED_ID)
                last_vitals_log = now

            # 6) لوحة المعلومات
            stamp = datetime.datetime.now().strftime("%H:%M:%S")
            dashboard = (f"{stamp} | FPS:{int(fps)} | In area:{len(patients)} | "
                         f"Temp:{temp_text} | Arduino:{arduino.status()}")
            if roi.drawing:
                dashboard += " | DRAWING (detection paused)"
            draw_dashboard(annotated, dashboard, temp_monitor.fever)

            cv2.imshow(WINDOW_NAME, annotated)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("s"):
                roi.toggle_lock()
            elif key == ord("c"):
                roi.clear()
            # إغلاق النافذة بزر X
            if cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        # إغلاق آمن حتى لو حدث خطأ
        voice.stop()
        arduino.close()
        if cap:
            cap.release()
        db.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
