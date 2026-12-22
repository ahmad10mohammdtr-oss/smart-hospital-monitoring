"""
fall_detector.py - منطق كشف السقوط (دوال رياضية + آلة حالات لكل مريض).
لا يعتمد على OpenCV ولا YOLO، لذلك يمكن اختباره بقيم اصطناعية.

لماذا أُعيدت كتابة المنطق؟
  الشرط القديم: (العرض/الارتفاع > 1) و (الرأس أسفل الحوض) في إطار واحد.
  - من يرقد على السرير (حالة طبيعية في المستشفى) يكون أفقياً => إنذار كاذب دائم.
  - الرأس لا يكون أسفل الحوض في الصورة إلا في بعض زوايا السقوط => سقوط لا يُكتشف.
  - نقطة جسم غير مكتشفة تأتي (0,0) => تُحسب كأنها أعلى الصورة => إنذار كاذب.
  - لا يوجد زمن: إطار واحد كافٍ لإطلاق الإنذار.

المنطق الجديد (ثلاثة شروط معاً):
  1) الجذع أفقي:  theta = atan2(|dx|, |dy|) لمتجه (منتصف الكتفين - منتصف الحوض).
     theta = 0 => واقف، 90 => مستلقٍ. مع Hysteresis: دخول > 60 وخروج < 45.
  2) هبوط سريع (drop): (cy_الآن - أعلى cy خلال آخر ثانية) / أكبر ارتفاع مستطيل خلال 3 ثوان.
     القسمة على طول الجسم تجعل القياس مستقلاً عن بُعد المريض عن الكاميرا.
     هذا ما يفرّق السقوط عن الاستلقاء البطيء على السرير.
  3) البقاء أفقياً FALL_CONFIRM_SEC ثانية => تأكيد السقوط (يمنع الانحناء والتعثر العابر).

الحالات: NORMAL -> SUSPECTED -> CONFIRMED -> (وقوف مستمر) -> NORMAL
"""
import math
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

import config

# أرقام نقاط الجسم في نموذج COCO المستخدم في YOLOv8-pose
L_SHOULDER, R_SHOULDER, L_HIP, R_HIP, L_KNEE, R_KNEE = 5, 6, 11, 12, 13, 14

STATE_NORMAL = "NORMAL"
STATE_SUSPECTED = "SUSPECTED"
STATE_CONFIRMED = "CONFIRMED"

_MIN_TORSO_PX = 10.0  # جذع أقصر من هذا غير موثوق لحساب الزاوية


# ======================================================================
# دوال رياضية صرفة
# ======================================================================
def _valid_points(kp_xy, kp_conf, indices, min_conf):
    """يرجع النقاط الموثوقة فقط: ثقة كافية وليست (0,0) (علامة 'غير مكتشفة' في YOLO)."""
    pts = []
    for i in indices:
        x, y = float(kp_xy[i][0]), float(kp_xy[i][1])
        c = 1.0 if kp_conf is None else float(kp_conf[i])
        if c >= min_conf and not (x == 0.0 and y == 0.0):
            pts.append((x, y))
    return pts


def _mean_point(pts):
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def torso_angle_deg(kp_xy, kp_conf=None, min_conf=config.POSE_CONF_MIN):
    """زاوية الجذع عن العمودي بالدرجات (0 واقف .. 90 مستلقٍ)، أو None إن لم تتوفر نقاط كافية."""
    if len(kp_xy) < 17:
        return None
    shoulders = _valid_points(kp_xy, kp_conf, (L_SHOULDER, R_SHOULDER), min_conf)
    hips = _valid_points(kp_xy, kp_conf, (L_HIP, R_HIP), min_conf)
    if not shoulders or not hips:
        return None
    sx, sy = _mean_point(shoulders)
    hx, hy = _mean_point(hips)
    dx, dy = abs(sx - hx), abs(sy - hy)
    if math.hypot(dx, dy) < _MIN_TORSO_PX:
        return None
    # atan2(|dx|, |dy|): الزاوية بين محور الجذع والمحور العمودي للصورة
    return math.degrees(math.atan2(dx, dy))


def hip_knee_gap(kp_xy, kp_conf=None, min_conf=config.POSE_CONF_MIN):
    """الفرق العمودي بين الحوض والركبة بالبكسل، أو None إن لم تتوفر النقاط."""
    if len(kp_xy) < 17:
        return None
    hips = _valid_points(kp_xy, kp_conf, (L_HIP, R_HIP), min_conf)
    knees = _valid_points(kp_xy, kp_conf, (L_KNEE, R_KNEE), min_conf)
    if not hips or not knees:
        return None
    return abs(_mean_point(hips)[1] - _mean_point(knees)[1])


def _hysteresis(previous, value, on_level, off_level):
    """مشغّل بعتبتين: يشتغل فوق on_level ويطفأ تحت off_level، وبينهما يحتفظ بحالته."""
    if value > on_level:
        return True
    if value < off_level:
        return False
    return previous


# ======================================================================
# حالة كل شخص
# ======================================================================
@dataclass
class FallResult:
    posture: str
    state: str
    fall_confirmed: bool       # True لحظة التأكيد فقط (مرة واحدة لكل سقوط)
    torso_angle: Optional[float]
    drop: float


@dataclass
class _TrackState:
    last_seen: float
    history: deque = field(default_factory=deque)   # (t, cy, box_height)
    horizontal: bool = False
    state: str = STATE_NORMAL
    last_drop_time: float = -math.inf
    suspected_since: float = 0.0
    upright_since: Optional[float] = None
    box: Optional[tuple] = None

class FallDetector:
    def __init__(self):
        self._tracks = {}

    # ------------------------------------------------------------------
    def _compute_drop(self, ts, now, cy, box_h):
        ts.history.append((now, cy, box_h))
        while ts.history and now - ts.history[0][0] > config.REF_HEIGHT_WINDOW_SEC:
         ts.history.popleft()
        ref_h = max(item[2] for item in ts.history)
        recent = [i for i in ts.history if now - i[0] <= config.DROP_WINDOW_SEC]
        highest_cy = min(i[1] for i in recent + list(ts.history)[-2:])
        return (cy - highest_cy) / ref_h if ref_h > 0 else 0.0
    
    def _inherit(self, box, now, present_ids):
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        best, best_d = None, float("inf")
        for tid, t in self._tracks.items():
            if tid in present_ids or t.box is None or now - t.last_seen > config.TRACK_FORGET_SEC:
                continue
            x1, y1, x2, y2 = t.box
            d = math.hypot(cx - (x1 + x2) / 2, cy - (y1 + y2) / 2)
            if d < max(x2 - x1, y2 - y1) and d < best_d:
                best, best_d = tid, d
        return None if best is None else self._tracks.pop(best)
    # ------------------------------------------------------------------
    def update(self, track_id, box, kp_xy, kp_conf, now, present_ids=()):
        x1, y1, x2, y2 = box
        width, height = max(x2 - x1, 1e-6), max(y2 - y1, 1e-6)
        cy = (y1 + y2) / 2.0

        ts = self._tracks.get(track_id)
        if ts is None:
            ts = self._inherit(box, now, present_ids) or _TrackState(last_seen=now)
            self._tracks[track_id] = ts
        ts.last_seen, ts.box = now, box

        # --- 1) هل الجسم أفقي؟ ---
        angle = torso_angle_deg(kp_xy, kp_conf)
        if angle is not None:
            ts.horizontal = _hysteresis(ts.horizontal, angle,
                                        config.TORSO_HORIZONTAL_ON_DEG,
                                        config.TORSO_HORIZONTAL_OFF_DEG)
        else:  # نقاط الجسم غير موثوقة (غطاء/حجب): نرجع لنسبة أبعاد المستطيل
            ts.horizontal = _hysteresis(ts.horizontal, width / height,
                                        config.BOX_AR_ON, config.BOX_AR_OFF)

        # --- 2) سرعة الهبوط ---
        drop = self._compute_drop(ts, now, cy, height)
        if drop >= config.DROP_THRESHOLD:
            ts.last_drop_time = now

        # --- 3) آلة الحالات ---
        confirmed_now = False
        if ts.state == STATE_NORMAL:
            if ts.horizontal and now - ts.last_drop_time <= config.DROP_LINK_SEC:
                ts.state = STATE_SUSPECTED
                ts.suspected_since = now
        elif ts.state == STATE_SUSPECTED:
            if not ts.horizontal:                      # نهض أو كان انحناءً عابراً
                ts.state = STATE_NORMAL
                ts.last_drop_time = -math.inf
            elif now - ts.suspected_since >= config.FALL_CONFIRM_SEC:
                ts.state = STATE_CONFIRMED
                ts.upright_since = None
                confirmed_now = True
        elif ts.state == STATE_CONFIRMED:
            if ts.horizontal:
                ts.upright_since = None
            elif ts.upright_since is None:
                ts.upright_since = now
            elif now - ts.upright_since >= config.FALL_RECOVER_SEC:
                ts.state = STATE_NORMAL
                ts.last_drop_time = -math.inf

        # --- التسمية ---
        if ts.state == STATE_CONFIRMED:
            posture = "FALL ALERT!"
        elif ts.state == STATE_SUSPECTED:
            posture = "Fall?"
        elif ts.horizontal:
            posture = "Lying"
        else:
            gap = hip_knee_gap(kp_xy, kp_conf)
            if gap is not None and gap < config.SITTING_HIP_KNEE_RATIO * height:
                posture = "Sitting"
            else:
                posture = "Standing"

        return FallResult(posture, ts.state, confirmed_now, angle, drop)

    def prune(self, now):
        """ينسى الأشخاص الذين لم يُرَوا منذ TRACK_FORGET_SEC (يمنع تسرب الذاكرة)."""
        stale = [tid for tid, ts in self._tracks.items()
                 if now - ts.last_seen > config.TRACK_FORGET_SEC]
        for tid in stale:
            del self._tracks[tid]
