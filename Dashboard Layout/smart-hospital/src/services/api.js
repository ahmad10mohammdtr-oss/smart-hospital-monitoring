const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const TOKEN_STORAGE_KEY = "sh_api_token";

export function setApiToken(token) {
  if (typeof token === "string" && token.trim()) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token.trim());
  }
}

export function getApiToken() {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

export function clearApiToken() {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
}

async function request(path, { method = "GET", body, token } = {}) {
  const activeToken = (token || getApiToken()).trim();
  if (!activeToken) {
    throw new Error("AUTH_REQUIRED");
  }

  const headers = {
    Authorization: `Bearer ${activeToken}`,
  };

  if (body !== undefined) {
    headers["Content-Type"] = "application/json; charset=utf-8";
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    signal: AbortSignal.timeout(8000), 
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (response.status === 401 || response.status === 403) {
    throw new Error(response.status === 401 ? "UNAUTHORIZED" : "FORBIDDEN");
  }

  if (!response.ok) {
    throw new Error(`API_ERROR_${response.status}`);
  }

  return response.json();
}

export function fetchPatients(token) {
  return request("/api/patients", { token });
}

export function fetchVitals({ trackId, limit = 50, token } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (trackId !== undefined && trackId !== null && trackId !== "") {
    params.set("track_id", String(trackId));
  }
  return request(`/api/vitals?${params.toString()}`, { token });
}

export function fetchAlerts({ trackId, limit = 50, token } = {}) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (trackId !== undefined && trackId !== null && trackId !== "") {
    params.set("track_id", String(trackId));
  }
  return request(`/api/alerts?${params.toString()}`, { token });
}

export function fetchRoiConfig(token) {
  return request("/api/roi", { token });
}

export function updateRoiConfig(roiPayload, token) {
  return request("/api/roi", {
    method: "PUT",
    body: roiPayload,
    token,
  });
}

export async function fetchSnapshotBlobUrl(snapshotUrl, token) {
  if (!snapshotUrl) return null;
  const activeToken = (token || getApiToken()).trim();
  if (!activeToken) throw new Error("AUTH_REQUIRED");

  const response = await fetch(`${API_BASE_URL}${snapshotUrl}`, {
    headers: { Authorization: `Bearer ${activeToken}` },
    signal: AbortSignal.timeout(8000),
  });

  if (!response.ok) return null;
  const blob = await response.blob();
  return URL.createObjectURL(blob);
}