"""
vision_analyzer.py - الإدراك البصري فقط: YOLO-pose + تتبع + رسم + تمويه الوجوه.
القرارات (سقوط/جلوس/استلقاء) في fall_detector.py، والتنبيهات في alert_manager.py.
هذه الوحدة لا تنبّه ولا تكتب في قاعدة البيانات؛ تعيد قائمة بالمرضى لـ main.py.
"""
import time
import cv2
from ultralytics import YOLO
import config
from modules.fall_detector import FallDetector
from modules.roi_manager import ROIManager

# ألوان BGR
POSTURE_COLORS = {
    "Standing": (0, 255, 0),
    "Sitting": (0, 165, 255),
    "Lying": (255, 200, 0),
    "Fall?": (0, 255, 255),
    "FALL ALERT!": (0, 0, 255),
}
IGNORED_COLOR = (128, 128, 128)


class VisionAnalyzer:
    def __init__(self, model_path=config.MODEL_PATH):
        self.model = YOLO(model_path)
        self.detector = FallDetector()

        @staticmethod
        def _blur_face(img, kp_xy, kp_conf, box):
            x1, y1, x2, y2 = box
            half = int(max(24, 0.12 * max(x2 - x1, y2 - y1)))
            if (kp_xy is not None and kp_xy[0][0] > 0 and kp_xy[0][1] > 0
                    and (kp_conf is None or kp_conf[0] >= config.POSE_CONF_MIN)):
                hx, hy = kp_xy[0]
                x1, y1, x2, y2 = hx - half, hy - half, hx + half, hy + half
            elif y2 - y1 > x2 - x1:
               y2 = y1 + 0.3 * (y2 - y1)
            h, w = img.shape[:2]
            x1, y1 = max(0, int(x1)), max(0, int(y1))
            x2, y2 = min(w, int(x2)), min(h, int(y2))
            if x2 - x1 < 4 or y2 - y1 < 4:
              return
            k = (half // 2) * 2 + 1
            img[y1:y2, x1:x2] = cv2.GaussianBlur(img[y1:y2, x1:x2], (k, k), 0)
        

    def process_frame(self, frame, monitoring_box, temp_text="--"):
        """
        تعيد (الإطار المرسوم، قائمة المرضى داخل منطقة المراقبة).
        كل مريض: {"track_id", "posture", "state", "fall_confirmed"}
        """
        patients = []
        try:
            now = time.time()
            result = self.model.track(frame, persist=True, conf=config.DETECT_CONF,
                                      verbose=False)[0]
            annotated = result.plot(boxes=False)

            if result.boxes is None or result.boxes.id is None or result.keypoints is None:
                if result.boxes is not None:
                    for b in result.boxes.xyxy.cpu().numpy():
                        self._blur_face(annotated, None, None, tuple(map(float, b)))
                self.detector.prune(now)
                return annotated, patients

            # التحويل إلى numpy مرة واحدة (تجنب مزامنة GPU عند كل مقارنة)
            boxes = result.boxes.xyxy.cpu().numpy()
            track_ids = result.boxes.id.int().cpu().tolist()
            kps_xy = result.keypoints.xy.cpu().numpy()
            kps_conf = (result.keypoints.conf.cpu().numpy()
                        if result.keypoints.conf is not None else None)

            for i, track_id in enumerate(track_ids):
                x1, y1, x2, y2 = (float(v) for v in boxes[i])
                kp_xy = kps_xy[i]
                kp_conf = kps_conf[i] if kps_conf is not None else None

                # الخصوصية: نموّه كل الوجوه حتى خارج منطقة المراقبة
                self._blur_face(annotated, kp_xy, kp_conf, (x1, y1, x2, y2))

                # الفلترة المكانية: مركز المستطيل داخل المنطقة؟

                res = self.detector.update(track_id, (x1, y1, x2, y2), kp_xy, kp_conf, now, set(track_ids))
                color = POSTURE_COLORS.get(res.posture, (255, 255, 255))
                cv2.rectangle(annotated, (int(x1), int(y1)), (int(x2), int(y2)), color, 2)
                label = f"ID:{track_id} | {res.posture}"
                text_y = int(y1) - 10 if y1 > 25 else int(y1) + 20
                cv2.putText(annotated, label, (int(x1), text_y),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

                patients.append({"track_id": track_id, "posture": res.posture,
                                 "state": res.state, "fall_confirmed": res.fall_confirmed})

            self.detector.prune(now)
            return annotated, patients

        except Exception as e:
            print(f"[Vision] خطأ في معالجة الإطار: {e}")
            return frame, []
