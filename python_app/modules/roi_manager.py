"""
roi_manager.py - رسم منطقة المراقبة بالماوس وحفظها.

أخطاء النسخة السابقة التي عولجت هنا:
  1) التأخر في الرسم: المستطيل كان يُرسم بعد استدعاء YOLO في نفس الحلقة، فيتحدث
     بمعدل الاستدلال (~8-15 إطار/ث) لا بمعدل الماوس. الحل في main.py: نوقف الاستدلال
     أثناء السحب فقط (self.drawing) فيصبح الرسم سلساً بسرعة الكاميرا.
  2) نقرة واحدة بلا سحب كانت تنتج مستطيلاً مساحته صفر ثم يُقفل فتُتجاهل كل الوجوه.
     الآن نرفض أي مستطيل أصغر من MIN_SIZE_PX ونُبقي المنطقة السابقة.
  3) الإحداثيات لم تكن تُقص على حدود الصورة، وإذا خرج الماوس من النافذة وأفلت الزر
     بقي الرسم عالقاً. الآن نقصّ الإحداثيات ونفحص علم زر الماوس.
  4) المنطقة كانت تضيع عند إعادة التشغيل. الآن تُخزَّن مُطبَّعة (0..1) في JSON
     فتبقى صحيحة حتى لو تغيرت دقة الكاميرا.
  5) السماكة: cv2.rectangle يرسم الخط متمركزاً على الإحداثي، فكلما زادت السماكة
     ابتعدت الحافة المرئية عن الحافة الحقيقية. نستخدم خطاً رفيعاً + تعبئة شفافة
     خفيفة لإبراز المنطقة بدل الخط السميك.
"""
import json
from pathlib import Path

import cv2
import numpy as np

import config

COLOR_EDIT = (0, 165, 255)    # BGR برتقالي: وضع التعديل
COLOR_LOCKED = (0, 255, 0)    # BGR أخضر: مثبتة


class ROIManager:
    MIN_SIZE_PX = 20
    BORDER_PX = 2
    FILL_ALPHA = 0.12

    def __init__(self, window_name, roi_file=config.ROI_FILE):
        self.window_name = window_name
        self.roi_file = Path(roi_file)
        self.frame_w = 0
        self.frame_h = 0
        self.drawing = False
        self.is_locked = False
        self._start = None       # مسودة السحب (بكسل)
        self._end = None
        self._roi_norm = None  # المنطقة المعتمدة (x1,y1,x2,y2) 1..مُطبَّعة 0..
        self._mtime = 0.0   # المنطقة المعتمدة (x1,y1,x2,y2) مُطبَّعة 0..1
        self._load()
        cv2.setMouseCallback(self.window_name, self._mouse_event)

    # ------------------------------------------------------------------
    # حجم الإطار والتحويل بين البكسل والقيم المُطبَّعة
    # ------------------------------------------------------------------
    def set_frame_size(self, width, height):
        self.frame_w, self.frame_h = int(width), int(height)

    def _to_norm(self, x1, y1, x2, y2):
        # القسمة على أبعاد الإطار تجعل المنطقة مستقلة عن الدقة
        w, h = max(self.frame_w, 1), max(self.frame_h, 1)
        return (min(x1, x2) / w, min(y1, y2) / h, max(x1, x2) / w, max(y1, y2) / h)

    def _to_px(self, norm):
        x1, y1, x2, y2 = norm
        return (int(x1 * self.frame_w), int(y1 * self.frame_h),
                int(x2 * self.frame_w), int(y2 * self.frame_h))

    # ------------------------------------------------------------------
    # الماوس
    # ------------------------------------------------------------------
    def _mouse_event(self, event, x, y, flags, param):
        if self.is_locked or self.frame_w == 0:
            return
        try:
            x = min(max(int(x), 0), self.frame_w - 1)  # قص على حدود الصورة
            y = min(max(int(y), 0), self.frame_h - 1)
            if event == cv2.EVENT_LBUTTONDOWN:
                self.drawing = True
                self._start = (x, y)
                self._end = (x, y)
            elif event == cv2.EVENT_MOUSEMOVE and self.drawing:
                if flags & cv2.EVENT_FLAG_LBUTTON:
                    self._end = (x, y)
                else:  # الزر أُفلت خارج النافذة ولم يصلنا LBUTTONUP
                    self._finish_drag(x, y)
            elif event == cv2.EVENT_LBUTTONUP and self.drawing:
                self._finish_drag(x, y)
        except Exception as e:
            self.drawing = False
            print(f"[ROI] خطأ في حدث الماوس: {e}")

    def _finish_drag(self, x, y):
        self._end = (x, y)
        self.drawing = False
        (x1, y1), (x2, y2) = self._start, self._end
        if abs(x2 - x1) >= self.MIN_SIZE_PX and abs(y2 - y1) >= self.MIN_SIZE_PX:
            self._roi_norm = self._to_norm(x1, y1, x2, y2)
        # وإلا نتجاهل النقرة العرضية ونُبقي المنطقة السابقة كما هي
        self._start = self._end = None

    # ------------------------------------------------------------------
    # الرسم
    # ------------------------------------------------------------------
    def _current_box_px(self):
        if self.drawing and self._start and self._end:  # المسودة أثناء السحب
            (x1, y1), (x2, y2) = self._start, self._end
            return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if self._roi_norm is not None and self.frame_w:
            return self._to_px(self._roi_norm)
        return None

    def draw_roi(self, frame):
        try:
            box = self._current_box_px()
            if box is None:
                return
            x1, y1, x2, y2 = box
            color = COLOR_LOCKED if self.is_locked else COLOR_EDIT

            # تعبئة شفافة على منطقة المستطيل فقط (أرخص بكثير من مزج الصورة كاملة):
            # out = (1 - a) * pixel + a * color
            region = frame[y1:y2, x1:x2]
            if region.size:
                tint = np.full_like(region, color)
                frame[y1:y2, x1:x2] = cv2.addWeighted(
                    region, 1.0 - self.FILL_ALPHA, tint, self.FILL_ALPHA, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, self.BORDER_PX)

            if self.is_locked:
                status = "Monitoring Area (LOCKED)  [s]=edit  [c]=clear"
            else:
                status = "Drag with mouse, press 's' to lock"
            text_y = y1 - 10 if y1 > 30 else y1 + 25  # لا يخرج النص خارج الشاشة
            cv2.putText(frame, status, (x1, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        except Exception as e:
            print(f"[ROI] خطأ في الرسم: {e}")

    # ------------------------------------------------------------------
    # القفل والحفظ والتحميل
    # ------------------------------------------------------------------
    def reload_if_changed(self):
        try:
            mtime = self.roi_file.stat().st_mtime
        except OSError:
            return
        if mtime != self._mtime and not self.drawing:
            self._mtime = mtime
            self._load()
            
    def toggle_lock(self):
        if self.is_locked:
            self.is_locked = False
            return
        if self._roi_norm is None:
            print("[ROI] ارسم منطقة أولاً قبل التثبيت.")
            return
        self.is_locked = True
        self._save()

    def clear(self):
        self._roi_norm = None
        self._start = self._end = None
        self.drawing = False
        self.is_locked = False
        try:
            self.roi_file.unlink(missing_ok=True)
        except OSError as e:
            print(f"[ROI] تعذر حذف ملف المنطقة: {e}")

    def _save(self):
        try:
            x1, y1, x2, y2 = self._roi_norm
            self.roi_file.write_text(
                json.dumps({"x1": x1, "y1": y1, "x2": x2, "y2": y2}), encoding="utf-8")
        except (OSError, TypeError) as e:
            print(f"[ROI] تعذر حفظ المنطقة: {e}")

    def _load(self):
        try:
            if not self.roi_file.exists():
                return
            d = json.loads(self.roi_file.read_text(encoding="utf-8"))
            vals = (float(d["x1"]), float(d["y1"]), float(d["x2"]), float(d["y2"]))
            if all(0.0 <= v <= 1.0 for v in vals) and vals[2] > vals[0] and vals[3] > vals[1]:
                self._roi_norm = vals
                self.is_locked = True  # منطقة محفوظة => نبدأ المراقبة بها فوراً
                print("[ROI] تم تحميل منطقة المراقبة المحفوظة.")
            else:
                print("[ROI] ملف المنطقة غير صالح، تم تجاهله.")
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"[ROI] تعذر تحميل المنطقة: {e}")

    # ------------------------------------------------------------------
    # الاستعلام
    # ------------------------------------------------------------------
    def get_monitoring_box(self):
        """يعيد (x1,y1,x2,y2) بالبكسل إذا كانت المنطقة مثبتة، وإلا None (= راقب كل الصورة)."""
        if self.is_locked and self._roi_norm is not None and self.frame_w:
            return self._to_px(self._roi_norm)
        return None

    @staticmethod
    def contains(box, x, y):
        x1, y1, x2, y2 = box
        return x1 <= x <= x2 and y1 <= y <= y2
