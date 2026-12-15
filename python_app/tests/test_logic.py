"""
اختبارات وحدة للنظام. شغّلها من مجلد python_app:
    python -m unittest discover -s tests -v
لا تحتاج كاميرا ولا أردوينو ولا ultralytics (تُستبدل بنماذج وهمية).
"""
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ---- نماذج وهمية للحزم غير المتوفرة (تُستعمل فقط إذا لم تكن مثبتة) ----
try:
    import serial  # noqa: F401
except ImportError:
    fake_serial = types.ModuleType("serial")

    class _SerialException(Exception):
        pass

    def _no_port(*a, **k):
        raise _SerialException("no port in tests")

    fake_serial.SerialException = _SerialException
    fake_serial.Serial = _no_port
    sys.modules["serial"] = fake_serial

try:
    import ultralytics  # noqa: F401
except ImportError:
    fake_ul = types.ModuleType("ultralytics")
    fake_ul.YOLO = lambda *a, **k: None
    sys.modules["ultralytics"] = fake_ul

import cv2  # noqa: E402

import config  # noqa: E402
from modules import fall_detector as fd  # noqa: E402
from modules.alert_manager import AlertManager, TemperatureMonitor  # noqa: E402
from modules.arduino_bridge import ArduinoBridge  # noqa: E402
from modules.database_manager import DatabaseManager  # noqa: E402


# ======================================================================
# أدوات توليد نقاط الجسم
# ======================================================================
def make_kp(kind, cx, cy, h):
    """يولّد 17 نقطة (COCO) لشخص واقف أو مستلقٍ حول المركز (cx, cy) وطول h."""
    kp = np.zeros((17, 2), dtype=float)
    if kind == "standing":
        kp[0] = (cx, cy - 0.45 * h)
        kp[5], kp[6] = (cx - 0.1 * h, cy - 0.30 * h), (cx + 0.1 * h, cy - 0.30 * h)
        kp[11], kp[12] = (cx - 0.08 * h, cy + 0.05 * h), (cx + 0.08 * h, cy + 0.05 * h)
        kp[13], kp[14] = (cx - 0.08 * h, cy + 0.28 * h), (cx + 0.08 * h, cy + 0.28 * h)
    elif kind == "lying":
        kp[0] = (cx - 0.45 * h, cy)
        kp[5], kp[6] = (cx - 0.30 * h, cy - 5), (cx - 0.30 * h, cy + 5)
        kp[11], kp[12] = (cx + 0.05 * h, cy - 5), (cx + 0.05 * h, cy + 5)
        kp[13], kp[14] = (cx + 0.30 * h, cy - 5), (cx + 0.30 * h, cy + 5)
    elif kind == "missing":
        pass  # كلها (0,0)
    return kp


def standing_box(cx=450, top=100, h=300, w=100):
    return (cx - w / 2, top, cx + w / 2, top + h)


def lying_box(cx=450, cy=380, w=270, h=80):
    return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)


def run_fall(det, track_id, frames):
    """frames: قائمة (t, box, kp, conf). تعيد قائمة النتائج."""
    return [det.update(track_id, box, kp, conf, t) for (t, box, kp, conf) in frames]


# ======================================================================
class TestTorsoAngle(unittest.TestCase):
    def test_standing_is_near_zero(self):
        a = fd.torso_angle_deg(make_kp("standing", 450, 250, 300))
        self.assertLess(a, 10)

    def test_lying_is_near_ninety(self):
        a = fd.torso_angle_deg(make_kp("lying", 450, 380, 300))
        self.assertGreater(a, 75)

    def test_missing_keypoints_returns_none_not_false_fall(self):
        # الخطأ القديم: النقاط (0,0) كانت تُحسب كأنها أعلى الصورة
        self.assertIsNone(fd.torso_angle_deg(make_kp("missing", 0, 0, 0)))

    def test_low_confidence_returns_none(self):
        conf = np.full(17, 0.1)
        self.assertIsNone(fd.torso_angle_deg(make_kp("standing", 450, 250, 300), conf))


class TestFallDetector(unittest.TestCase):
    def standing_frames(self, t0, t1, step=0.1):
        n = int(round((t1 - t0) / step))
        return [(t0 + i * step, standing_box(), make_kp("standing", 450, 250, 300), None)
                for i in range(n)]

    def test_real_fall_confirmed_exactly_once(self):
        det = fd.FallDetector()
        frames = self.standing_frames(0, 3)
        # سقوط سريع خلال نصف ثانية ثم بقاء مستلقياً 4 ثوان
        for i in range(5):
            f = (i + 1) / 5
            cy = 250 + 130 * f
            box = lying_box(cy=cy) if f > 0.6 else standing_box(cx=450, top=100 + 280 * f)
            kind = "lying" if f > 0.6 else "standing"
            frames.append((3 + i * 0.1, box, make_kp(kind, 450, cy, 300), None))
        for i in range(40):
            frames.append((3.5 + i * 0.1, lying_box(), make_kp("lying", 450, 380, 300), None))
        results = run_fall(det, 1, frames)
        self.assertEqual(sum(r.fall_confirmed for r in results), 1)
        self.assertEqual(results[-1].posture, "FALL ALERT!")
        # يجب ألا يتأكد قبل مرور FALL_CONFIRM_SEC على الاشتباه
        first_confirm = next(f[0] for f, r in zip(frames, results) if r.fall_confirmed)
        self.assertGreaterEqual(first_confirm, 3.3 + config.FALL_CONFIRM_SEC - 0.2)

    def test_slow_lying_on_bed_is_not_a_fall(self):
        # الاستلقاء البطيء (الحالة الطبيعية في المستشفى) لا يجب أن يُنبّه أبداً
        det = fd.FallDetector()
        frames = self.standing_frames(0, 3)
        steps = 100  # 10 ثوان من الانتقال التدريجي
        for i in range(steps):
            f = (i + 1) / steps
            cy = 250 + 130 * f
            h = 300 - 220 * f
            w = 100 + 170 * f
            kind = "lying" if f > 0.5 else "standing"
            box = (450 - w / 2, cy - h / 2, 450 + w / 2, cy + h / 2)
            frames.append((3 + i * 0.1, box, make_kp(kind, 450, cy, 300), None))
        for i in range(100):
            frames.append((13 + i * 0.1, lying_box(), make_kp("lying", 450, 380, 300), None))
        results = run_fall(det, 1, frames)
        self.assertFalse(any(r.fall_confirmed for r in results))
        self.assertEqual(results[-1].posture, "Lying")

    def test_brief_bend_recovers_without_alert(self):
        det = fd.FallDetector()
        frames = self.standing_frames(0, 3)
        for i in range(8):  # أفقي 0.8 ثانية مع هبوط ثم ينهض
            frames.append((3 + i * 0.1, lying_box(), make_kp("lying", 450, 380, 300), None))
        frames += [(3.8 + i * 0.1, standing_box(), make_kp("standing", 450, 250, 300), None)
                   for i in range(30)]
        results = run_fall(det, 1, frames)
        self.assertFalse(any(r.fall_confirmed for r in results))
        self.assertEqual(results[-1].state, fd.STATE_NORMAL)

    def test_fall_detected_via_box_when_keypoints_missing(self):
        det = fd.FallDetector()
        none_kp = make_kp("missing", 0, 0, 0)
        zero_conf = np.zeros(17)
        frames = [(i * 0.1, standing_box(), none_kp, zero_conf) for i in range(30)]
        frames += [(3 + i * 0.1, lying_box(), none_kp, zero_conf) for i in range(40)]
        results = run_fall(det, 1, frames)
        self.assertEqual(sum(r.fall_confirmed for r in results), 1)

    def test_recovery_returns_to_normal_and_allows_next_fall(self):
        det = fd.FallDetector()
        frames = self.standing_frames(0, 3)
        frames += [(3 + i * 0.1, lying_box(), make_kp("lying", 450, 380, 300), None) for i in range(40)]
        frames += [(7 + i * 0.1, standing_box(), make_kp("standing", 450, 250, 300), None) for i in range(50)]
        results = run_fall(det, 1, frames)
        self.assertEqual(results[-1].state, fd.STATE_NORMAL)

    def test_prune_forgets_old_tracks(self):
        det = fd.FallDetector()
        det.update(7, standing_box(), make_kp("standing", 450, 250, 300), None, 0.0)
        det.prune(100.0)
        self.assertEqual(det._tracks, {})

    def test_sitting_label(self):
        det = fd.FallDetector()
        kp = make_kp("standing", 450, 250, 300)
        kp[13] = (kp[13][0], kp[11][1] + 10)  # الركبتان بمستوى الحوض تقريباً
        kp[14] = (kp[14][0], kp[12][1] + 10)
        r = det.update(1, standing_box(), kp, None, 0.0)
        self.assertEqual(r.posture, "Sitting")


# ======================================================================
class TestTemperatureMonitor(unittest.TestCase):
    def test_debounce_and_hysteresis(self):
        m = TemperatureMonitor()
        events = [m.update(38.1) for _ in range(config.FEVER_CONFIRM_READINGS)]
        self.assertEqual(events[:-1], [None] * (config.FEVER_CONFIRM_READINGS - 1))
        self.assertEqual(events[-1], "FEVER_ON")
        self.assertIsNone(m.update(37.8))          # بين العتبتين: تبقى الحالة
        self.assertTrue(m.fever)
        self.assertEqual(m.update(37.5), "FEVER_OFF")

    def test_single_dip_resets_counter(self):
        m = TemperatureMonitor()
        seq = [38.1] * 4 + [37.0] + [38.1] * 4
        self.assertTrue(all(m.update(t) is None for t in seq))

    def test_none_is_ignored(self):
        self.assertIsNone(TemperatureMonitor().update(None))


# ======================================================================
class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "t.db")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_write_and_read_back(self):
        self.assertTrue(self.db.log_vital(3, 36.8, "Standing"))
        self.assertTrue(self.db.log_vital(3, 36.9, "Lying"))
        self.assertTrue(self.db.log_alert(3, "FALL ALERT", "x.jpg"))
        self.assertEqual(self.db.count_rows("Vitals_Log"), 2)
        self.assertEqual(self.db.count_rows("Patients"), 1)   # بلا تكرار
        self.assertEqual(self.db.count_rows("Alerts"), 1)
        v = self.db.get_recent_vitals(1)[0]
        self.assertEqual(v["posture"], "Lying")
        self.assertIsInstance(v["temperature"], float)

    def test_non_numeric_temperature_becomes_null(self):
        self.db.log_vital(1, "abc", "Standing")
        self.assertIsNone(self.db.get_recent_vitals(1)[0]["temperature"])
        self.db.log_vital(1, None, "Standing")
        self.assertIsNone(self.db.get_recent_vitals(1)[0]["temperature"])

    def test_unknown_table_rejected(self):
        with self.assertRaises(ValueError):
            self.db.count_rows("Alerts; DROP TABLE Alerts")

    def test_concurrent_writers_do_not_lose_rows(self):
        def worker(n):
            for _ in range(50):
                self.db.log_alert(n, "T")
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(self.db.count_rows("Alerts"), 400)

    def test_closed_db_does_not_crash(self):
        self.db.close()
        self.assertFalse(self.db.log_alert(1, "X"))
        self.assertEqual(self.db.get_recent_alerts(), [])

    def test_unwritable_path_does_not_crash(self):
        bad = DatabaseManager(Path(self.tmp.name) / "no_such_dir" / "x.db")
        self.assertIsNone(bad.conn)
        self.assertFalse(bad.log_alert(1, "X"))


# ======================================================================
class FakeSerial:
    def __init__(self):
        self.data = b""
        self.closed = False

    @property
    def in_waiting(self):
        return len(self.data)

    def read(self, n):
        out, self.data = self.data[:n], self.data[n:]
        return out

    def reset_input_buffer(self):
        self.data = b""

    def close(self):
        self.closed = True


class TestArduinoBridge(unittest.TestCase):
    def make(self, **kw):
        b = ArduinoBridge(port="NOPE", **kw)  # الاتصال الحقيقي يفشل بأمان في الاختبار
        self.assertIsNone(b.arduino)
        b.arduino = FakeSerial()
        b._ready_at = 0
        b._flush_pending = False
        return b

    def test_partial_line_is_not_parsed(self):
        b = self.make()
        b.arduino.data = b"36.4\r\n36.6\r\n3"
        self.assertAlmostEqual(b.update(), 36.5, places=6)
        b.arduino.data = b"6.8\r\n"          # يكمل "3" السابقة => 36.8
        self.assertAlmostEqual(b.update(), (36.4 + 36.6 + 36.8) / 3, places=6)

    def test_garbage_and_out_of_range_ignored(self):
        b = self.make()
        b.arduino.data = b"\xff\xfe\n nan\nabc\n99.0\n12.0\n"
        self.assertIsNone(b.update())
        self.assertIsNone(b.temperature)

    def test_returns_latest_not_oldest_when_buffer_backlogged(self):
        b = self.make(window=1)
        b.arduino.data = b"36.0\n36.1\n36.2\n37.9\n"
        self.assertAlmostEqual(b.update(), 37.9, places=6)

    def test_offset_calibration(self):
        b = self.make(offset=1.5)
        b.arduino.data = b"35.0\n"
        self.assertAlmostEqual(b.update(), 36.5, places=6)

    def test_stale_reading_expires(self):
        b = self.make()
        b.arduino.data = b"36.5\n"
        b.update()
        self.assertEqual(b.status(), "Connected")
        b._last_data_time -= 100
        self.assertIsNone(b.temperature)
        self.assertEqual(b.status(), "No Data")

    def test_runaway_buffer_is_cleared(self):
        b = self.make()
        b.arduino.data = b"x" * 1000
        self.assertIsNone(b.update())
        self.assertEqual(len(b._buffer), 0)

    def test_disconnect_is_handled(self):
        import serial as s
        b = self.make()

        class Boom(FakeSerial):
            @property
            def in_waiting(self):
                raise s.SerialException("unplugged")
        b.arduino = Boom()
        self.assertIsNone(b.update())
        self.assertIsNone(b.arduino)
        self.assertEqual(b.status(), "Not Found")


# ======================================================================
class TestROI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = Path(self.tmp.name) / "roi.json"
        self.patch = mock.patch.object(cv2, "setMouseCallback", lambda *a, **k: None)
        self.patch.start()
        from modules.roi_manager import ROIManager
        self.ROI = ROIManager
        self.roi = ROIManager("w", roi_file=self.file)
        self.roi.set_frame_size(1280, 720)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def drag(self, p1, p2, up=True):
        self.roi._mouse_event(cv2.EVENT_LBUTTONDOWN, *p1, cv2.EVENT_FLAG_LBUTTON, None)
        self.roi._mouse_event(cv2.EVENT_MOUSEMOVE, *p2, cv2.EVENT_FLAG_LBUTTON, None)
        if up:
            self.roi._mouse_event(cv2.EVENT_LBUTTONUP, *p2, 0, None)

    def test_drag_lock_and_box(self):
        self.drag((400, 300), (100, 100))   # سحب بالعكس أيضاً يعمل
        self.roi.toggle_lock()
        self.assertEqual(self.roi.get_monitoring_box(), (100, 100, 400, 300))

    def test_single_click_is_discarded_not_locked_as_zero_area(self):
        self.drag((50, 50), (50, 50))
        self.roi.toggle_lock()
        self.assertFalse(self.roi.is_locked)
        self.assertIsNone(self.roi.get_monitoring_box())

    def test_accidental_click_keeps_previous_roi(self):
        self.drag((100, 100), (400, 300))
        self.drag((700, 500), (702, 501))
        self.roi.toggle_lock()
        self.assertEqual(self.roi.get_monitoring_box(), (100, 100, 400, 300))

    def test_release_outside_window_finishes_drag_and_clamps(self):
        self.roi._mouse_event(cv2.EVENT_LBUTTONDOWN, 100, 100, cv2.EVENT_FLAG_LBUTTON, None)
        self.roi._mouse_event(cv2.EVENT_MOUSEMOVE, 200, 200, cv2.EVENT_FLAG_LBUTTON, None)
        self.roi._mouse_event(cv2.EVENT_MOUSEMOVE, 5000, -50, 0, None)  # الزر أُفلت خارجاً
        self.assertFalse(self.roi.drawing)
        self.roi.toggle_lock()
        self.assertEqual(self.roi.get_monitoring_box(), (100, 0, 1279, 100))

    def test_persistence_and_resolution_independence(self):
        self.drag((128, 72), (640, 360))
        self.roi.toggle_lock()
        data = json.loads(self.file.read_text())
        self.assertAlmostEqual(data["x1"], 0.1)
        again = self.ROI("w", roi_file=self.file)
        again.set_frame_size(640, 360)            # دقة مختلفة => المنطقة تتناسب
        self.assertTrue(again.is_locked)
        self.assertEqual(again.get_monitoring_box(), (64, 36, 320, 180))

    def test_corrupt_file_is_ignored(self):
        self.file.write_text("{not json")
        r = self.ROI("w", roi_file=self.file)
        self.assertIsNone(r._roi_norm)

    def test_events_ignored_while_locked(self):
        self.drag((100, 100), (400, 300))
        self.roi.toggle_lock()
        self.drag((10, 10), (900, 600))
        self.assertEqual(self.roi.get_monitoring_box(), (100, 100, 400, 300))

    def test_draw_fills_and_borders(self):
        self.drag((100, 100), (400, 300))
        self.roi.toggle_lock()
        frame = np.zeros((720, 1280, 3), np.uint8)
        self.roi.draw_roi(frame)
        self.assertEqual(tuple(int(v) for v in frame[200, 200]), (0, 31, 0))  # 255*0.12=30.6 => 31
        self.assertEqual(tuple(int(v) for v in frame[100, 250]), (0, 255, 0))  # الحافة
        self.assertEqual(tuple(int(v) for v in frame[600, 900]), (0, 0, 0))   # خارج المنطقة لم يتغير

    def test_clear(self):
        self.drag((100, 100), (400, 300))
        self.roi.toggle_lock()
        self.roi.clear()
        self.assertFalse(self.file.exists())
        self.assertIsNone(self.roi.get_monitoring_box())


# ======================================================================
class TestAlerts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "a.db")
        self.snap = mock.patch.object(config, "SNAPSHOT_DIR", Path(self.tmp.name) / "snaps")
        self.snap.start()
        self.alerts = AlertManager(self.db)

    def tearDown(self):
        self.snap.stop()
        self.db.close()
        self.tmp.cleanup()

    def wait_rows(self, n, timeout=3):
        end = time.time() + timeout
        while time.time() < end:
            if self.db.count_rows("Alerts") >= n:
                return True
            time.sleep(0.05)
        return False

    def test_cooldown_is_per_patient(self):
        frame = np.zeros((100, 100, 3), np.uint8)
        self.assertTrue(self.alerts.trigger_fall(1, frame))
        self.assertFalse(self.alerts.trigger_fall(1, frame))   # نفس المريض: صمت
        self.assertTrue(self.alerts.trigger_fall(2, frame))    # مريض آخر: ينبّه (كان يُبتلع سابقاً)
        self.assertTrue(self.wait_rows(2))
        files = list((Path(self.tmp.name) / "snaps").glob("*.jpg"))
        self.assertEqual(len(files), 2)
        paths = {r["snapshot_path"] for r in self.db.get_recent_alerts()}
        self.assertEqual(paths, {str(f) for f in files})

    def test_fever_and_voice_logged_with_cooldown(self):
        self.assertTrue(self.alerts.trigger_fever(38.4))
        self.assertFalse(self.alerts.trigger_fever(38.5))
        self.assertTrue(self.alerts.trigger_voice("مساعدة"))
        types_ = {r["alert_type"] for r in self.db.get_recent_alerts()}
        self.assertIn("FEVER ALERT (38.4C)", types_)
        self.assertIn("VOICE SOS (مساعدة)", types_)

    def test_snapshot_survives_non_ascii_path(self):
        arabic_dir = Path(self.tmp.name) / "لقطات"
        with mock.patch.object(config, "SNAPSHOT_DIR", arabic_dir):
            arabic_dir.mkdir()
            path = self.alerts._save_snapshot(np.zeros((50, 50, 3), np.uint8), 9)
        self.assertTrue(path and os.path.getsize(path) > 0)


# ======================================================================
class FakeTensor:
    def __init__(self, arr):
        self.arr = np.asarray(arr)

    def cpu(self):
        return self

    def numpy(self):
        return self.arr

    def int(self):
        return FakeTensor(self.arr.astype(int))

    def tolist(self):
        return self.arr.tolist()


class FakeResult:
    def __init__(self, orig, people):
        self.orig = orig
        if people:
            self.boxes = types.SimpleNamespace(
                xyxy=FakeTensor([p[1] for p in people]),
                id=FakeTensor([p[0] for p in people]))
            self.keypoints = types.SimpleNamespace(
                xy=FakeTensor([p[2] for p in people]),
                conf=FakeTensor([np.ones(17) for _ in people]))
        else:
            self.boxes = types.SimpleNamespace(xyxy=FakeTensor(np.zeros((0, 4))), id=None)
            self.keypoints = None

    def plot(self, boxes=True):
        return self.orig.copy()


class FakeModel:
    def __init__(self):
        self.script = []

    def track(self, frame, **kw):
        return [FakeResult(frame, self.script.pop(0))]


class TestVisionPipeline(unittest.TestCase):
    def test_full_pipeline_fall_roi_and_privacy(self):
        from modules import vision_analyzer as va
        with mock.patch.object(va, "YOLO", lambda *a, **k: FakeModel()):
            vision = va.VisionAnalyzer()
        clock = [1000.0]
        frame = np.full((720, 1280, 3), 90, np.uint8)
        roi_box = (200, 0, 1000, 720)
        outsider = (9, (1100, 100, 1200, 400), make_kp("standing", 1150, 250, 300))

        timeline = []
        for i in range(30):
            timeline.append((clock[0] + i * 0.1, [(1, standing_box(), make_kp("standing", 450, 250, 300)), outsider]))
        for i in range(5):
            timeline.append((1003 + i * 0.1, [(1, lying_box(cy=380), make_kp("lying", 450, 380, 300)), outsider]))
        for i in range(40):
            timeline.append((1003.5 + i * 0.1, [(1, lying_box(), make_kp("lying", 450, 380, 300)), outsider]))
        timeline.append((1010.0, []))   # لا أحد في الإطار

        vision.model.script = [p for _, p in timeline]
        confirmed, outside_seen, last_annotated = 0, False, None
        with mock.patch("time.time", lambda: clock[0]):
            for t, _ in timeline:
                clock[0] = t
                annotated, patients = vision.process_frame(frame, roi_box, "36.5C")
                last_annotated = annotated
                ids = {p["track_id"] for p in patients}
                outside_seen |= 9 in ids
                confirmed += sum(p["fall_confirmed"] for p in patients)
        self.assertEqual(confirmed, 1)
        self.assertFalse(outside_seen, "الشخص خارج المنطقة يجب ألا يُحلَّل")
        self.assertEqual(last_annotated.shape, frame.shape)

    def test_model_exception_returns_original_frame(self):
        from modules import vision_analyzer as va
        with mock.patch.object(va, "YOLO", lambda *a, **k: FakeModel()):
            vision = va.VisionAnalyzer()
        frame = np.zeros((100, 100, 3), np.uint8)
        out, patients = vision.process_frame(frame, None)   # script فارغ => pop من قائمة فارغة
        self.assertIs(out, frame)
        self.assertEqual(patients, [])

    def test_blur_changes_face_region_at_image_edge(self):
        from modules import vision_analyzer as va
        img = np.random.randint(0, 255, (200, 200, 3), np.uint8)
        before = img.copy()
        kp = np.zeros((17, 2))
        kp[0] = (5, 5)  # أنف عند الزاوية: يجب ألا ينهار
        va.VisionAnalyzer._blur_face(img, kp, np.ones(17), (0, 0, 100, 150))
        self.assertFalse(np.array_equal(img, before))


if __name__ == "__main__":
    unittest.main()
