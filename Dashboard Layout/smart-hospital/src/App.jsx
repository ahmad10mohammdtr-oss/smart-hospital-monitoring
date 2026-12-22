// npm i gsap @gsap/react lucide-react   (Tailwind CSS must be enabled)
import { useRef, useState, useEffect } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { Cpu, Radio, Mic, Database, Volume2, VolumeX, Thermometer , Bell, Lightbulb, Activity, Timer, Video } from "lucide-react";
import HospitalApiPanel from "./components/HospitalApiPanel";

gsap.registerPlugin(useGSAP);

const COOLDOWN_MS = 10000;
const OK = [[330,105],[300,150],[360,150],[285,205],[375,205],[312,245],[348,245],[310,300],[350,300],[308,355],[352,355]];
const FALL = [[150,350],[205,335],[205,367],[245,322],[245,382],[300,340],[300,364],[370,336],[370,362],[440,340],[440,360]];
const BONES = [[1,2],[1,3],[2,4],[1,5],[2,6],[5,6],[5,7],[6,8],[7,9],[8,10],[0,1],[0,2]];
const ROI = { x: 220, y: 70, w: 220, h: 250 };
const pad = (n) => String(n).padStart(2, "0");
const clock = () => { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
const MODES = [["normal", "Normal"], ["fall", "Simulate Fall"], ["fever", "Simulate Fever"], ["full", "Full Emergency"]];

export default function App() {
  const root = useRef(null);
  const bar = useRef(null);
  const idRef = useRef(2);
  const cooldownUntil = useRef(0);
  const tempRef = useRef(37.0);
  const [mode, setMode] = useState("normal");
  const [muted, setMuted] = useState(false);
  const [pose, setPose] = useState(OK);
  const [hist, setHist] = useState(Array(15).fill(37.0));
  const [cooling, setCooling] = useState(false);
  const [remaining, setRemaining] = useState(0);
  const [blocked, setBlocked] = useState(0);
  const [logs, setLogs] = useState([{ id: 1, time: "09:12:40", type: "FALL_DETECTED", detail: "Torso 71° · outside ROI" }]);

  const fall = mode === "fall" || mode === "full";
  const fever = mode === "fever" || mode === "full";
  const sos = mode === "full";
  const emergency = mode !== "normal";
  const temp = hist[hist.length - 1];
  const hot = temp > 38.0;
  const neon = fall ? "#ef4444" : "#22d3ee";

  // LM35 simulation, 1 reading per second
  useEffect(() => {
    const t = setInterval(() => {
      const target = fever ? 39.8 + Math.random() * 0.4 : 36.8 + Math.random() * 0.4;
      tempRef.current = tempRef.current + (target - tempRef.current) * 0.45;
      const v = Math.min(41, Math.max(36.8, tempRef.current));
      setHist((h) => [...h.slice(1), v]);
    }, 1000);
    return () => clearInterval(t);
  }, [fever]);

  // Cooldown countdown
  useEffect(() => {
    if (!cooling) return;
    const t = setInterval(() => {
      const left = Math.max(0, cooldownUntil.current - Date.now());
      setRemaining(left / 1000);
      if (left <= 0) setCooling(false);
    }, 100);
    return () => clearInterval(t);
  }, [cooling]);

  // Web Audio alarm: rhythmic two-tone beep, stopped cleanly on normal / mute
  useEffect(() => {
    if (!emergency || muted) return;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    ctx.resume?.();
    const beep = (f, at, dur) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "triangle"; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.exponentialRampToValueAtTime(0.25, at + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, at + dur);
      o.connect(g); g.connect(ctx.destination);
      o.start(at); o.stop(at + dur + 0.05);
    };
    const pattern = () => {
      const t = ctx.currentTime, hi = mode === "fever" ? 740 : 988;
      beep(hi, t, 0.16); beep(hi, t + 0.24, 0.16);
      if (mode === "full") beep(hi * 1.25, t + 0.48, 0.2);
    };
    pattern();
    const id = setInterval(pattern, mode === "full" ? 1100 : 1500);
    return () => { clearInterval(id); ctx.close(); };
  }, [mode, muted, emergency]);

  // GSAP: entrance
  useGSAP(() => {
    gsap.from(".card", { opacity: 0, y: 26, duration: 0.7, ease: "power3.out", stagger: 0.1 });
  }, { scope: root });

  // GSAP: persistent red pulse, cleanly killed on return to normal
  useGSAP(() => {
    const els = gsap.utils.toArray(".pulse-card");
    if (emergency) {
      gsap.to(els, { borderColor: "#ef4444", boxShadow: "0 0 30px rgba(239,68,68,0.55)", duration: 0.6, repeat: -1, yoyo: true, ease: "sine.inOut" });
    } else {
      gsap.killTweensOf(els);
      gsap.set(els, { clearProps: "borderColor,boxShadow" });
    }
    return () => gsap.killTweensOf(els);
  }, { scope: root, dependencies: [emergency] });

  // GSAP: bounce-in emergency banner
  useGSAP(() => {
    if (emergency) gsap.fromTo(".banner", { y: -140, opacity: 0 }, { y: 0, opacity: 1, duration: 1.1, ease: "bounce.out" });
  }, { scope: root, dependencies: [emergency] });

  // GSAP: slide-down for new log rows
  useGSAP(() => {
    gsap.fromTo(".row-new", { y: -26, opacity: 0, backgroundColor: "rgba(239,68,68,0.35)" },
      { y: 0, opacity: 1, backgroundColor: "rgba(239,68,68,0)", duration: 0.7, ease: "power3.out", stagger: 0.15,
        onComplete() { document.querySelectorAll(".row-new").forEach((e) => e.classList.remove("row-new")); } });
  }, { scope: root, dependencies: [logs.length] });

  const tweenPose = (to) => {
    const cur = { v: pose.flat() }, tgt = to.flat();
    gsap.killTweensOf(cur);
    gsap.to(cur, { v: tgt, duration: 1.2, ease: "power2.inOut", onUpdate: () => {
      const out = []; for (let i = 0; i < cur.v.length; i += 2) out.push([cur.v[i], cur.v[i + 1]]); setPose(out);
    } });
  };

  const logIncident = (m) => {
    if (Date.now() < cooldownUntil.current) { setBlocked((b) => b + 1); return; } // anti-spam
    cooldownUntil.current = Date.now() + COOLDOWN_MS;
    setBlocked(0); setCooling(true); setRemaining(10);
    gsap.killTweensOf(bar.current);
    gsap.fromTo(bar.current, { width: "100%" }, { width: "0%", duration: COOLDOWN_MS / 1000, ease: "none" });
    const mk = (type, detail) => ({ id: idRef.current++, time: clock(), type, detail });
    const rows = [];
    if (m === "fall" || m === "full") rows.push(mk("FALL_DETECTED", "Torso 84° · outside bed ROI"));
    if (m === "fever" || m === "full") rows.push(mk("FEVER_ALERT", "LM35 > 38.0°C threshold"));
    if (m === "full") rows.push(mk("VOICE_SOS", "Distress phrase detected"));
    setLogs((l) => [...rows.reverse().map((r) => ({ ...r, fresh: true })), ...l]);
  };

  const choose = (m) => {
    setMode(m);
    tweenPose(m === "fall" || m === "full" ? FALL : OK);
    if (m !== "normal") logIncident(m);
  };

  // sparkline geometry
  const W = 300, H = 80, MIN = 35.5, MAX = 41;
  const y = (v) => H - ((v - MIN) / (MAX - MIN)) * H;
  const pts = hist.map((v, i) => [(i / 14) * W, y(v)]);
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) d += ` Q${pts[i][0]},${pts[i][1]} ${(pts[i][0] + pts[i + 1][0]) / 2},${(pts[i][1] + pts[i + 1][1]) / 2}`;
  d += ` L${pts[14][0]},${pts[14][1]}`;
  const line = hot ? "#ef4444" : "#22d3ee";

  // pose geometry
  const mid = (a, b) => [(pose[a][0] + pose[b][0]) / 2, (pose[a][1] + pose[b][1]) / 2];
  const [sx, sy] = mid(1, 2), [hx, hy] = mid(5, 6);
  const torso = Math.round((Math.atan2(Math.abs(hx - sx), Math.abs(hy - sy)) * 180) / Math.PI);
  const xs = pose.map((p) => p[0]), ys = pose.map((p) => p[1]);
  const box = { x: Math.min(...xs) - 22, y: Math.min(...ys) - 24, w: Math.max(...xs) - Math.min(...xs) + 44, h: Math.max(...ys) - Math.min(...ys) + 48 };

  const status = [
    [Cpu, "AI Engine", "YOLOv8-Pose (Active)"],
    [Radio, "Edge Node", "Arduino Uno | COM8 @ 115200 Baud"],
    [Mic, "Audio", "Voice SOS Multithreading Ready"],
    [Database, "Storage", "Simulated"],
  ];
  const leds = [
    [Lightbulb, "LED · Pin 8", "Fall alert", fall],
    [Lightbulb, "LED · Pin 9", "Fever alert", fever],
    [Bell, "Active Buzzer · Pin 10", "Audible alarm", emergency],
    [Mic, "Voice SOS", sos ? "Distress call detected" : "Listening", sos],
  ];
  const banner = mode === "fall" ? "FALL DETECTED" : mode === "fever" ? `FEVER ALERT ${temp.toFixed(1)}°C` : "FULL EMERGENCY: Fall + Fever + Voice SOS";

  return (
    <div ref={root} className="min-h-screen bg-slate-950 text-slate-200 p-4 md:p-6 pb-28 font-sans">
      {/* Emergency banner */}
      <div className="fixed inset-x-0 top-3 z-50 flex justify-center pointer-events-none px-3">
        {emergency && (
          <div className="banner pointer-events-auto flex items-center gap-3 rounded-lg border border-red-500 bg-red-950/95 px-5 py-3 shadow-[0_0_40px_rgba(239,68,68,0.5)]">
            <Bell className="text-red-400" size={22} />
            <div>
              <p className="font-bold text-red-300">{banner}</p>
              <p className="text-xs text-red-200/80">Room 204 · Bed 2 · Simulation only</p>
            </div>
          </div>
        )}
      </div>

      {/* Status bar */}
      <header className="card flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-slate-900 p-3 mb-5">
        <div className="mr-2">
          <h1 className="font-bold text-white">Smart Hospital</h1>
          <p className="text-xs text-slate-500">AI Patient Monitoring</p>
        </div>
       <span className="rounded border border-amber-400 px-2 py-1 text-xs font-bold text-amber-300">DEMO · بيانات محاكاة</span>
        {status.map(([Icon, k, v]) => (
          <div key={k} className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
            <span className="relative flex h-2.5 w-2.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-500" />
            </span>
            <Icon size={14} className="text-slate-400" />
            <span className="text-xs"><span className="text-slate-500">{k}:</span> <span className="font-mono">{v}</span></span>
          </div>
        ))}
        <button onClick={() => setMuted((m) => !m)}
          className="ml-auto flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-1.5 text-sm hover:border-cyan-400 transition">
          {muted ? <VolumeX size={16} className="text-red-400" /> : <Volume2 size={16} className="text-cyan-400" />}
          {muted ? "Unmute Alarm" : "Mute Alarm"}
        </button>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Camera */}
        <section className="card lg:col-span-2 rounded-xl border border-slate-800 bg-slate-900 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="flex items-center gap-2 font-semibold"><Video size={16} className="text-slate-400" /> Camera · YOLOv8-Pose</h2>
            <span className="font-mono tabular-nums text-xs text-slate-400">CAM-01 · 30 FPS · 640×400</span>
          </div>
          <svg viewBox="0 0 640 400" className="w-full rounded-lg bg-slate-950" role="img" aria-label="Camera feed with pose estimation">
            <defs><pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse"><path d="M32 0H0V32" fill="none" stroke="#0f1b2d" /></pattern></defs>
            <rect width="640" height="400" fill="url(#grid)" />
            <line x1="0" y1="385" x2="640" y2="385" stroke="#1e293b" strokeWidth="2" />
            <rect x={ROI.x} y={ROI.y} width={ROI.w} height={ROI.h} fill={neon} fillOpacity="0.05" stroke={neon} strokeWidth="2" strokeDasharray="10 7" />
            <text x={ROI.x + 8} y={ROI.y + 20} fill={neon} fontSize="13" fontFamily="monospace">ROI · Patient bed</text>
            <rect x={box.x} y={box.y} width={box.w} height={box.h} fill="none" stroke={neon} strokeWidth="2" />
            <rect x={box.x} y={box.y - 22} width={fall ? 150 : 110} height="22" fill={neon} />
            <text x={box.x + 6} y={box.y - 6} fill="#020617" fontSize="12" fontWeight="700" fontFamily="monospace">{fall ? "person 0.97 FALL" : "person 0.94"}</text>
            {BONES.map(([a, b], i) => <line key={i} x1={pose[a][0]} y1={pose[a][1]} x2={pose[b][0]} y2={pose[b][1]} stroke={neon} strokeWidth="3" strokeLinecap="round" />)}
            {pose.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r="5" fill="#fff" stroke={neon} strokeWidth="2.5" />)}
            <text x="14" y="24" fill="#94a3b8" fontSize="13" fontFamily="monospace">torso_angle: {torso}°</text>
            <text x="14" y="44" fill={fall ? "#f87171" : "#94a3b8"} fontSize="13" fontFamily="monospace">ground_dist: {fall ? "LOW" : "SAFE"}</text>
            {sos && <text x="14" y="64" fill="#f87171" fontSize="13" fontFamily="monospace">voice_sos: TRIGGERED</text>}
            <circle cx="612" cy="22" r="6" fill="#ef4444" /><text x="566" y="27" fill="#cbd5e1" fontSize="12" fontFamily="monospace">REC</text>
          </svg>
        </section>

        <div className="space-y-5">
          {/* Vitals */}
          <section className="card pulse-card rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="flex items-center gap-2 font-semibold mb-3"><Thermometer size={16} className="text-slate-400" /> Vital Signs</h2>
            <p className="text-xs text-slate-500">Body temperature · LM35 · A0</p>
            <p className={`font-mono tabular-nums text-5xl font-bold mt-1 ${hot ? "text-red-400" : "text-cyan-300"}`}>
              {temp.toFixed(1)}<span className="text-xl text-slate-500">°C</span>
            </p>
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-20 mt-3" preserveAspectRatio="none" aria-label="Temperature sparkline">
              <line x1="0" x2={W} y1={y(38)} y2={y(38)} stroke="#475569" strokeDasharray="4 4" />
              <path d={d} fill="none" stroke={line} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              <circle cx={pts[14][0]} cy={pts[14][1]} r="3.5" fill={line} />
            </svg>
            <div className="flex justify-between font-mono tabular-nums text-xs text-slate-500 mt-1">
              <span>last 15 s</span><span>limit 38.0°C</span>
            </div>
          </section>

          {/* Hardware alerts */}
          <section className="card pulse-card rounded-xl border border-slate-800 bg-slate-900 p-4">
            <h2 className="flex items-center gap-2 font-semibold mb-3"><Activity size={16} className="text-slate-400" /> Alarm Hardware</h2>
            <ul className="space-y-2.5">
              {leds.map(([Icon, name, sub, on]) => (
                <li key={name} className="flex items-center gap-3">
                  <span className={`flex h-8 w-8 items-center justify-center rounded-lg border ${on ? "border-red-500 bg-red-500/15 text-red-400 shadow-[0_0_14px_rgba(239,68,68,0.6)]" : "border-slate-700 bg-slate-950 text-slate-500"}`}>
                    <Icon size={15} />
                  </span>
                  <span className="flex-1 text-sm">{name}<span className="block text-xs text-slate-500">{sub}</span></span>
                  <span className={`font-mono text-xs ${on ? "text-red-400" : "text-slate-500"}`}>{on ? "ON" : "OFF"}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>

        {/* SQLite log */}
        <section className="card lg:col-span-3 rounded-xl border border-slate-800 bg-slate-900 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <h2 className="flex items-center gap-2 font-semibold"><Database size={16} className="text-slate-400" /> SQLite · alarms table</h2>
            <div className="flex items-center gap-3">
              {cooling && (
                <span className="rounded-full border border-amber-500/50 bg-amber-500/10 px-3 py-1 text-xs text-amber-300">
                  Anti-Spam Active (Logging Paused){blocked > 0 && <span className="font-mono tabular-nums"> · {blocked} blocked</span>}
                </span>
              )}
              <div className="w-56">
                <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
                  <span className="flex items-center gap-1"><Timer size={12} /> Cooldown: 10s</span>
                  <span className="font-mono tabular-nums">{cooling ? remaining.toFixed(1) : "0.0"}s</span>
                </div>
                <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div ref={bar} className="h-full rounded-full bg-amber-400" style={{ width: "0%" }} />
                </div>
              </div>
            </div>
          </div>
          <div className="grid grid-cols-[60px_90px_160px_1fr] gap-3 border-b border-slate-800 pb-2 text-xs text-slate-500">
            <span>ID</span><span>Time</span><span>Event</span><span>Detail</span>
          </div>
          <div className="max-h-64 overflow-y-auto">
            {logs.map((r) => (
              <div key={r.id} className={`${r.fresh ? "row-new" : ""} grid grid-cols-[60px_90px_160px_1fr] gap-3 border-b border-slate-800/70 py-2.5 text-sm`}>
                <span className="font-mono tabular-nums text-slate-500">#{String(r.id).padStart(3, "0")}</span>
                <span className="font-mono tabular-nums text-slate-400">{r.time}</span>
                <span className="font-mono text-red-400">{r.type}</span>
                <span className="text-slate-300">{r.detail}</span>
              </div>
            ))}
          </div>
          <HospitalApiPanel />
        </section>
      </div>

      {/* Floating demo controls */}
      <div className="fixed inset-x-0 bottom-5 z-40 flex justify-center px-3">
        <div className="flex flex-wrap justify-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/95 p-1.5 shadow-2xl backdrop-blur">
          {MODES.map(([m, label]) => (
            <button key={m} onClick={() => choose(m)}
              className={`rounded-lg px-4 py-2 text-sm font-medium transition ${mode === m
                ? m === "normal" ? "bg-cyan-500 text-slate-950" : "bg-red-500 text-white shadow-[0_0_16px_rgba(239,68,68,0.6)]"
                : "text-slate-300 hover:bg-slate-800"}`}>
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}