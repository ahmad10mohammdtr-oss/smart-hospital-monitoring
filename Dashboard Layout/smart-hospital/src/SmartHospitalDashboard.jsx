// npm i gsap @gsap/react
// يتطلب Tailwind CSS مفعّلاً في المشروع
import { useRef, useState, useEffect } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";

gsap.registerPlugin(useGSAP);

const COOLDOWN = 15; // ثوانٍ — مؤقت التبريد
const NORMAL_POSE = [
  [330, 105], [300, 150], [360, 150], [285, 205], [375, 205],
  [312, 245], [348, 245], [310, 300], [350, 300], [308, 355], [352, 355],
]; // nose, Lsh, Rsh, Lel, Rel, Lhip, Rhip, Lkn, Rkn, Lank, Rank
const FALL_POSE = [
  [150, 350], [205, 335], [205, 367], [245, 322], [245, 382],
  [300, 340], [300, 364], [370, 336], [370, 362], [440, 340], [440, 360],
];
const BONES = [[1, 2], [1, 3], [2, 4], [1, 5], [2, 6], [5, 6], [5, 7], [6, 8], [7, 9], [8, 10], [0, 1], [0, 2]];
const ROI = { x: 220, y: 70, w: 220, h: 250 };

const pad = (n) => String(n).padStart(2, "0");
const clock = () => {
  const d = new Date();
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
};

export default function SmartHospitalDashboard() {
  const root = useRef(null);
  const toastRef = useRef(null);
  const [emergency, setEmergency] = useState(false);
  const [pose, setPose] = useState(NORMAL_POSE);
  const [temp, setTemp] = useState(36.6);
  const [toast, setToast] = useState(null);
  const [cooldownLeft, setCooldownLeft] = useState(0);
  const cooldownUntil = useRef(0);
  const nextId = useRef(3);
  const [logs, setLogs] = useState([
    { id: 1, time: "09:12:40", type: "قراءة حيوية", detail: "36.5°C — طبيعي", level: "ok" },
    { id: 2, time: "09:41:07", type: "سقوط", detail: "زاوية الجذع 68° — تم التسجيل", level: "alert" },
  ]);

  // حرارة طبيعية متذبذبة (LM35 على A0 بعد Average Filter)
  useEffect(() => {
    if (emergency) return;
    const t = setInterval(() => setTemp(36.4 + Math.random() * 0.4), 1500);
    return () => clearInterval(t);
  }, [emergency]);

  // عدّاد مؤقت التبريد
  useEffect(() => {
    const t = setInterval(() => {
      setCooldownLeft(Math.max(0, Math.ceil((cooldownUntil.current - Date.now()) / 1000)));
    }, 500);
    return () => clearInterval(t);
  }, []);

  // 1) دخول متتالي للبطاقات
  useGSAP(() => {
    gsap.from(".card", { opacity: 0, y: 28, duration: 0.7, ease: "power3.out", stagger: 0.14 });
  }, { scope: root });

  // 2) وميض أحمر مستمر للبطاقات الحيوية + موجة الصوت
  useGSAP(() => {
    if (!emergency) return;
    gsap.to(".vital", {
      boxShadow: "0 0 38px rgba(255,46,77,0.85), inset 0 0 22px rgba(255,46,77,0.35)",
      backgroundColor: "rgba(120,10,30,0.55)",
      duration: 0.55, repeat: -1, yoyo: true, ease: "sine.inOut",
    });
    gsap.to(".led-on", { opacity: 0.35, duration: 0.3, repeat: -1, yoyo: true });
    gsap.to(".wave", {
      scaleY: () => 0.4 + Math.random() * 1.6, duration: 0.25,
      repeat: -1, yoyo: true, stagger: { each: 0.05, repeat: -1, yoyo: true }, ease: "none",
    });
  }, { scope: root, dependencies: [emergency], revertOnUpdate: true });

  // 3) إشعار ارتدادي
  useGSAP(() => {
    if (toast && toastRef.current) {
      gsap.fromTo(toastRef.current, { y: -180, opacity: 0, scale: 0.8 },
        { y: 0, opacity: 1, scale: 1, duration: 1.1, ease: "bounce.out" });
    }
  }, { dependencies: [toast] });

  // 4) انزلاق الصفوف الجديدة
  useGSAP(() => {
    gsap.fromTo(".row-new", { y: -36, opacity: 0, backgroundColor: "rgba(255,46,77,0.5)" },
      { y: 0, opacity: 1, backgroundColor: "rgba(255,46,77,0.08)", duration: 0.8, ease: "power3.out", stagger: 0.18 });
  }, { scope: root, dependencies: [logs.length] });

  const tweenPose = (to) => {
    const state = { p: pose.map((q) => [...q]) };
    const flat = { v: state.p.flat() };
    const target = to.flat();
    gsap.to(flat, {
      v: target, duration: 1.4, ease: "power2.inOut",
      onUpdate: () => {
        const f = flat.v, out = [];
        for (let i = 0; i < f.length; i += 2) out.push([f[i], f[i + 1]]);
        setPose(out);
      },
    });
  };

  const showToast = (t) => {
    setToast(t);
    clearTimeout(showToast.h);
    showToast.h = setTimeout(() => setToast(null), 7000);
  };

  const triggerEmergency = () => {
    if (Date.now() < cooldownUntil.current) {
      showToast({
        title: "تم تجاهل الحدث المكرر",
        body: `مؤقت التبريد فعّال — ${cooldownLeft} ث متبقية. لم يُسجَّل صف جديد في SQLite.`,
        muted: true,
      });
      return;
    }
    cooldownUntil.current = Date.now() + COOLDOWN * 1000;
    setEmergency(true);
    tweenPose(FALL_POSE);
    const fever = { v: temp };
    gsap.to(fever, { v: 39.4, duration: 2.4, ease: "power1.out", onUpdate: () => setTemp(fever.v) });
    const t = clock();
    setLogs((l) => [
      { id: nextId.current++, time: t, type: "سقوط", detail: "زاوية الجذع 84° — خارج ROI", level: "alert", isNew: true },
      { id: nextId.current++, time: t, type: "استغاثة صوتية", detail: "Voice SOS — تم رصد نداء", level: "alert", isNew: true },
      { id: nextId.current++, time: t, type: "حمى", detail: "39.4°C — فوق الحد 38°C", level: "alert", isNew: true },
      ...l,
    ]);
    showToast({
      title: "خطر: حالة طوارئ مركبة",
      body: "سقوط (84°) + استغاثة صوتية + حمى 39.4°C — غرفة 204، سرير 2",
    });
  };

  const reset = () => {
    setEmergency(false);
    tweenPose(NORMAL_POSE);
    const v = { v: temp };
    gsap.to(v, { v: 36.6, duration: 1.5, onUpdate: () => setTemp(v.v) });
    setToast(null);
  };

  // هندسة الجسد
  const mid = (a, b) => [(pose[a][0] + pose[b][0]) / 2, (pose[a][1] + pose[b][1]) / 2];
  const [sx, sy] = mid(1, 2), [hx, hy] = mid(5, 6);
  const angle = Math.round(Math.abs((Math.atan2(hx - sx, hy - sy) * 180) / Math.PI - 0) % 180);
  const torso = Math.min(angle > 90 ? 180 - angle : angle, 90) || 0;
  const xs = pose.map((p) => p[0]), ys = pose.map((p) => p[1]);
  const box = { x: Math.min(...xs) - 22, y: Math.min(...ys) - 24, w: Math.max(...xs) - Math.min(...xs) + 44, h: Math.max(...ys) - Math.min(...ys) + 48 };
  const fever = temp >= 38;
  const neon = emergency ? "#ff2e4d" : "#22d3ee";
  const accent = emergency ? "border-[#ff2e4d]/70" : "border-cyan-400/30";

  return (
    <div ref={root} dir="rtl" className="min-h-screen bg-[#05080f] text-slate-200 p-5 md:p-8"
      style={{ fontFamily: "'Tajawal', system-ui, sans-serif" }}>
      <style>{`@import url('https://fonts.googleapis.com/css2?family=Tajawal:wght@400;500;700;800&display=swap');
        .wave{transform-origin:center}`}</style>

      {/* إشعار */}
      {toast && (
        <div ref={toastRef} className={`fixed top-5 left-1/2 -translate-x-1/2 z-50 w-[min(92vw,460px)] rounded-xl border p-4 backdrop-blur
          ${toast.muted ? "border-cyan-400/50 bg-[#0a1a24]/95" : "border-[#ff2e4d] bg-[#2a0610]/95 shadow-[0_0_40px_rgba(255,46,77,0.6)]"}`}>
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className={`font-extrabold text-lg ${toast.muted ? "text-cyan-300" : "text-[#ff6b81]"}`}>{toast.title}</p>
              <p className="text-sm text-slate-300 mt-1 leading-relaxed">{toast.body}</p>
            </div>
            <button onClick={() => setToast(null)} className="text-slate-400 hover:text-white" aria-label="إغلاق">✕</button>
          </div>
        </div>
      )}

      {/* الترويسة */}
      <header className="card flex flex-wrap items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl md:text-3xl font-extrabold text-white">المستشفى الذكي</h1>
          <p className="text-sm text-slate-400 mt-1">لوحة مراقبة المرضى بالذكاء الاصطناعي — غرفة 204 / سرير 2</p>
        </div>
        <div className="flex items-center gap-3">
          <span className={`text-sm px-3 py-1.5 rounded-full border ${emergency ? "border-[#ff2e4d] text-[#ff6b81]" : "border-cyan-400/50 text-cyan-300"}`}>
            {emergency ? "حالة إنذار" : "الحالة طبيعية"}
          </span>
          <button onClick={triggerEmergency}
            className="px-5 py-2.5 rounded-lg font-bold bg-[#ff2e4d] text-white hover:bg-[#ff4b66] transition shadow-[0_0_20px_rgba(255,46,77,0.5)]">
            محاكاة طوارئ
          </button>
          <button onClick={reset} className="px-4 py-2.5 rounded-lg border border-slate-600 hover:border-cyan-400 transition">
            إعادة الضبط
          </button>
        </div>
      </header>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div className="xl:col-span-8 space-y-6">
          {/* الرؤية والتحليل */}
          <section className={`card vital-cam rounded-2xl border ${accent} bg-[#07111c] p-4`}>
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-bold text-lg">الرؤية والتحليل — YOLOv8 Pose</h2>
              <span className="text-xs text-slate-400">30 إطار/ث • 640×400</span>
            </div>
            <svg viewBox="0 0 640 400" className="w-full rounded-lg bg-[#030a12]" role="img" aria-label="بث الكاميرا مع تقدير الوضعية">
              <defs>
                <pattern id="g" width="32" height="32" patternUnits="userSpaceOnUse">
                  <path d="M32 0H0V32" fill="none" stroke="#0e2233" strokeWidth="1" />
                </pattern>
              </defs>
              <rect width="640" height="400" fill="url(#g)" />
              <line x1="0" y1="385" x2="640" y2="385" stroke="#16384f" strokeWidth="2" />
              <rect x={ROI.x} y={ROI.y} width={ROI.w} height={ROI.h} fill={neon} fillOpacity="0.05"
                stroke={neon} strokeWidth="2" strokeDasharray="10 7" />
              <text x={ROI.x + 8} y={ROI.y + 20} fill={neon} fontSize="14">ROI — سرير المريض</text>
              <rect x={box.x} y={box.y} width={box.w} height={box.h} fill="none" stroke={neon} strokeWidth="2" />
              <rect x={box.x} y={box.y - 22} width={emergency ? 150 : 128} height="22" fill={neon} />
              <text x={box.x + 6} y={box.y - 6} fill="#021018" fontSize="13" fontWeight="700">
                {emergency ? "person 0.97 • سقوط" : "person 0.94"}
              </text>
              {BONES.map(([a, b], i) => (
                <line key={i} x1={pose[a][0]} y1={pose[a][1]} x2={pose[b][0]} y2={pose[b][1]} stroke={neon} strokeWidth="3" strokeLinecap="round" />
              ))}
              {pose.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="5" fill="#fff" stroke={neon} strokeWidth="2.5" />)}
              <text x="14" y="26" fill="#7dd3fc" fontSize="14">زاوية الجذع: {torso}°</text>
              <text x="14" y="46" fill={emergency ? "#ff6b81" : "#7dd3fc"} fontSize="14">
                المسافة من الأرض: {emergency ? "قريبة جداً" : "آمنة"}
              </text>
              <circle cx="612" cy="24" r="6" fill="#ff2e4d" />
              <text x="560" y="29" fill="#cbd5e1" fontSize="13">LIVE</text>
            </svg>
          </section>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* المؤشرات الحيوية */}
            <section className={`card vital rounded-2xl border ${accent} bg-[#07111c] p-5`}>
              <h2 className="font-bold text-lg mb-4">المؤشرات الحيوية</h2>
              <p className="text-sm text-slate-400">درجة الحرارة — LM35 / المنفذ A0</p>
              <p className="text-6xl font-extrabold mt-2 tabular-nums" style={{ color: neon, textShadow: `0 0 18px ${neon}88` }} dir="ltr">
                {temp.toFixed(1)}<span className="text-2xl">°C</span>
              </p>
              <div className="mt-5 h-2 rounded-full bg-slate-800 overflow-hidden">
                <div className="h-full rounded-full transition-all duration-300"
                  style={{ width: `${Math.min(100, Math.max(0, ((temp - 34) / 7) * 100))}%`, background: neon }} />
              </div>
              <p className="text-xs text-slate-400 mt-3">
                {fever ? "حمى: القراءة فوق 38°C" : "ضمن النطاق الطبيعي (36–37.5°C)"} • Baud 115200
              </p>
            </section>

            {/* التنبيهات */}
            <section className={`card vital rounded-2xl border ${accent} bg-[#07111c] p-5`}>
              <h2 className="font-bold text-lg mb-4">نظام التنبيهات</h2>
              <ul className="space-y-3 text-sm">
                {[
                  ["LED أحمر — سقوط هندسي", "المنفذ 8", emergency],
                  ["LED — حمى / حالة حيوية", "المنفذ 9", emergency && fever],
                  ["الطنان النشط", "المنفذ 10", emergency],
                ].map(([name, pin, on]) => (
                  <li key={name} className="flex items-center gap-3">
                    <span className={`w-4 h-4 rounded-full ${on ? "led-on bg-[#ff2e4d] shadow-[0_0_14px_#ff2e4d]" : "bg-cyan-900 shadow-[0_0_8px_#0e7490]"}`} />
                    <span className="flex-1">{name}</span>
                    <span className="text-slate-500">{pin}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-4 pt-4 border-t border-slate-700/60">
                <div className="flex items-center justify-between mb-2 text-sm">
                  <span>استغاثة صوتية (Voice SOS)</span>
                  <span className={emergency ? "text-[#ff6b81]" : "text-slate-500"}>{emergency ? "تم رصد نداء" : "يستمع…"}</span>
                </div>
                <div className="flex items-center gap-1 h-10" dir="ltr">
                  {Array.from({ length: 24 }).map((_, i) => (
                    <span key={i} className="wave flex-1 rounded-full h-6" style={{ background: neon, opacity: emergency ? 1 : 0.3, transform: emergency ? undefined : "scaleY(0.25)" }} />
                  ))}
                </div>
              </div>
            </section>
          </div>
        </div>

        {/* أرشفة الحوادث */}
        <section className={`card xl:col-span-4 rounded-2xl border ${accent} bg-[#07111c] p-5 flex flex-col`}>
          <div className="flex items-center justify-between mb-1">
            <h2 className="font-bold text-lg">أرشفة الحوادث</h2>
            <span className="text-xs text-slate-400">SQLite • alarms</span>
          </div>
          <p className="text-xs mb-4" style={{ color: cooldownLeft ? "#7dd3fc" : "#64748b" }}>
            {cooldownLeft ? `مؤقت التبريد فعّال: ${cooldownLeft} ث — الأحداث المكررة تُتجاهل` : "مؤقت التبريد جاهز"}
          </p>
          <div className="grid grid-cols-[70px_1fr] gap-x-3 text-xs text-slate-500 pb-2 border-b border-slate-700/60">
            <span>الوقت</span><span>الحدث</span>
          </div>
          <div className="overflow-y-auto max-h-[560px] pr-1">
            {logs.map((r) => (
              <div key={r.id}
                className={`${r.isNew ? "row-new" : ""} grid grid-cols-[70px_1fr] gap-x-3 py-3 border-b border-slate-800 text-sm`}>
                <span className="tabular-nums text-slate-400" dir="ltr">{r.time}</span>
                <div>
                  <p className={`font-bold ${r.level === "alert" ? "text-[#ff6b81]" : "text-cyan-300"}`}>{r.type}</p>
                  <p className="text-slate-400 text-xs mt-0.5">{r.detail}</p>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}