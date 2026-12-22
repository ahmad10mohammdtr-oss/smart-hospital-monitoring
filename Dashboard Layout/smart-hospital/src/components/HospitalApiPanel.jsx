import { useEffect, useState } from "react";
import {
  clearApiToken,
  fetchAlerts,
  fetchPatients,
  fetchSnapshotBlobUrl,
  fetchVitals,
  getApiToken,
  setApiToken,
} from "../services/api";

export default function HospitalApiPanel() {
  const [tokenInput, setTokenInput] = useState(() => getApiToken());
  const [status, setStatus] = useState(getApiToken() ? "connected" : "locked");
  const [error, setError] = useState("");
  const [patients, setPatients] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [vitals, setVitals] = useState([]);
  const [snapshotUrl, setSnapshotUrl] = useState(null);

  async function loadData(activeToken) {
    setError("");
    setStatus("loading");
    try {
      const [p, a, v] = await Promise.all([
        fetchPatients(activeToken),
        fetchAlerts({ limit: 10, token: activeToken }),
        fetchVitals({ limit: 10, token: activeToken }),
      ]);
      setPatients(p);
      setAlerts(a);
      setVitals(v);
      setStatus("connected");
    } catch (err) {
      setStatus("locked");
      if (err.message === "UNAUTHORIZED") setError("الرمز غير صحيح أو مفقود (401).");
      else if (err.message === "FORBIDDEN") setError("الصلاحية غير كافية (403).");
      else setError("تعذر الاتصال بالخادم المحلي.");
    }
  }

  useEffect(() => {
    const saved = getApiToken();
    if (saved) loadData(saved);
  }, []);

  useEffect(() => {
    return () => {
      if (snapshotUrl) URL.revokeObjectURL(snapshotUrl);
    };
  }, [snapshotUrl]);

  async function handleConnect(e) {
    e.preventDefault();
    const cleaned = tokenInput.trim();
    if (!cleaned) return;
    setApiToken(cleaned);
    await loadData(cleaned);
  }

  function handleDisconnect() {
    clearApiToken();
    setTokenInput("");
    setPatients([]);
    setAlerts([]);
    setVitals([]);
    if (snapshotUrl) {
      URL.revokeObjectURL(snapshotUrl);
      setSnapshotUrl(null);
    }
    setStatus("locked");
  }

   async function handlePreviewSnapshot(alertItem) {
    if (!alertItem.snapshot_url) return;
    setError("");
    try {
      const blobUrl = await fetchSnapshotBlobUrl(alertItem.snapshot_url);
      if (!blobUrl) throw new Error("NOT_FOUND");
      setSnapshotUrl(blobUrl);
    } catch {
      setError("تعذر تحميل اللقطة.");
    }
  }

  return (
    <section dir="rtl" className="p-4 space-y-4 border rounded-lg">
      <form onSubmit={handleConnect} className="flex flex-wrap gap-2 items-center">
        <input
          type="password"
          value={tokenInput}
          onChange={(e) => setTokenInput(e.target.value)}
          placeholder="أدخل رمز القراءة (Bearer Token) للجلسة"
          className="px-3 py-2 border rounded flex-1 min-w-60"
        />
        <button type="submit" className="px-4 py-2 rounded bg-black text-white">
          اتصال
        </button>
        {status === "connected" && (
          <button
            type="button"
            onClick={handleDisconnect}
            className="px-3 py-2 rounded border"
          >
            فصل
          </button>
        )}
      </form>

      {error && <p className="text-sm text-red-600">{error}</p>}

      {status === "connected" && (
        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <h3 className="font-semibold mb-2">المرضى ({patients.length})</h3>
            <ul className="text-sm space-y-1">
              {patients.slice(0, 6).map((p) => (
                <li key={p.track_id}>
                  #{p.track_id} — {p.patient_name}
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h3 className="font-semibold mb-2">التنبيهات ({alerts.length})</h3>
            <ul className="text-sm space-y-1">
              {alerts.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-2">
                  <span>
                    {a.alert_type} ({a.timestamp})
                  </span>
                  {a.snapshot_url && (
                    <button
                      type="button"
                      onClick={() => handlePreviewSnapshot(a)}
                      className="underline text-xs"
                    >
                      معاينة
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h3 className="font-semibold mb-2">آخر القياسات ({vitals.length})</h3>
            <ul className="text-sm space-y-1">
                        {vitals.slice(0, 6).map((v) => (
                <li key={v.id}>
                  {v.track_id != null ? `#${v.track_id}` : `سرير ${v.bed_id ?? "—"}`}:{" "}
                  {[v.temperature != null && `${v.temperature.toFixed(1)}°C`, v.posture]
                    .filter(Boolean)
                    .join(" — ")}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {snapshotUrl && (
        <div className="pt-2">
          <img src={snapshotUrl} alt="لقطة تنبيه" className="max-h-64 rounded border" />
        </div>
      )}
    </section>
  );
}
