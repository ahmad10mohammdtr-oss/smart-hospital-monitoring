from __future__ import annotations

import hmac
import json
import os
import re
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from contextlib import closing
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "patient_monitor.db"
ROI_PATH = BASE_DIR / "roi_config.json"
SNAPSHOTS_DIR = (BASE_DIR / "Fall_Snapshots").resolve()

READ_TOKEN = os.getenv("API_READ_TOKEN", "")
ADMIN_TOKEN = os.getenv("API_ADMIN_TOKEN", "")
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))

if not READ_TOKEN or not ADMIN_TOKEN:
    raise RuntimeError("Missing API_READ_TOKEN or API_ADMIN_TOKEN in environment variables.")
if READ_TOKEN == ADMIN_TOKEN:
    raise RuntimeError("Tokens must be different.")

class Utf8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"


app = FastAPI(
    title="Smart Hospital Secure API",
    default_response_class=Utf8JSONResponse,
    docs_url=None,      # إخفاء Swagger في الوضع الافتراضي
    redoc_url=None,
    openapi_url=None,
)

# Rate limit بسيط في الذاكرة لكل IP
_request_buckets: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def security_headers_and_rate_limit(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _request_buckets[client_ip]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_PER_MINUTE:
        return Utf8JSONResponse(status_code=429, content={"detail": "Too many requests"})
    bucket.append(now)

    try:
        response = await call_next(request)
    except HTTPException:
        raise
    except Exception:
        return Utf8JSONResponse(status_code=500, content={"detail": "Internal server error"})

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


# في Starlette/FastAPI يُنفّذ آخر middleware يُضاف أولاً، لذا نضيف CORSMiddleware بعد middleware الأمان
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "PUT", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    return authorization.removeprefix("Bearer ").strip()


def require_reader(authorization: str | None = Header(default=None)) -> str:
    token = _extract_bearer_token(authorization)
    valid_read = hmac.compare_digest(token.encode(), READ_TOKEN.encode())
    valid_admin = hmac.compare_digest(token.encode(), ADMIN_TOKEN.encode())
    if not (valid_read or valid_admin):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return "admin" if valid_admin else "reader"


def require_admin(authorization: str | None = Header(default=None)) -> str:
    token = _extract_bearer_token(authorization)
    if not hmac.compare_digest(token.encode(), ADMIN_TOKEN.encode()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
    return "admin"


def get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def ensure_audit_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Audit_Log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_role TEXT NOT NULL,
            action TEXT NOT NULL,
            target TEXT NOT NULL,
            details TEXT NOT NULL,
            client_ip TEXT NOT NULL,
            timestamp TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


class RoiConfig(BaseModel):
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)

    @field_validator("x2")
    @classmethod
    def check_x_order(cls, v: float, info):
        if "x1" in info.data and v <= info.data["x1"]:
            raise ValueError("x2 must be greater than x1")
        return v

    @field_validator("y2")
    @classmethod
    def check_y_order(cls, v: float, info):
        if "y1" in info.data and v <= info.data["y1"]:
            raise ValueError("y2 must be greater than y1")
        return v


@app.get("/api/patients", dependencies=[Depends(require_reader)])
def list_patients() -> list[dict[str, Any]]:
    with closing(get_db_connection()) as conn:
        rows = conn.execute(
            "SELECT track_id, patient_name FROM Patients ORDER BY track_id ASC"
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/vitals", dependencies=[Depends(require_reader)])
def list_vitals(
    track_id: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict[str, Any]]:
    with closing(get_db_connection()) as conn:
        if track_id is not None:
            rows = conn.execute(
                """
                SELECT id, track_id, temperature, posture, timestamp,
                bed_id FROM Vitals_Log
                WHERE track_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (track_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, track_id, temperature, posture, timestamp,
                bed_id FROM Vitals_Log
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/alerts", dependencies=[Depends(require_reader)])
def list_alerts(
    track_id: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[dict[str, Any]]:
    with closing(get_db_connection()) as conn:
        if track_id is not None:
            rows = conn.execute(
                """
                SELECT id, track_id, alert_type, snapshot_path, timestamp,
                bed_id FROM Alerts
                WHERE track_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (track_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, track_id, alert_type, snapshot_path, timestamp,
                bed_id FROM Alerts
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    results = []
    for r in rows:
        item = dict(r)
        snap = item.get("snapshot_path") or ""
        safe_name = Path(snap).name
        item["snapshot_url"] = f"/api/snapshots/{safe_name}" if safe_name else None
        results.append(item)
    return results

def log_access(role: str, target: str, request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    with closing(get_db_connection()) as conn:
        ensure_audit_table(conn)
        conn.execute(
            "INSERT INTO Audit_Log (actor_role, action, target, details, client_ip) "
            "VALUES (?, 'VIEW', ?, '', ?)", (role, target, ip))
        conn.commit()

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.(jpg|jpeg|png|webp)$", re.IGNORECASE)


@app.get("/api/snapshots/{filename}")
def get_snapshot(filename: str, request: Request, role: str = Depends(require_reader)):
    if not _SAFE_FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    target = (SNAPSHOTS_DIR / filename).resolve()
    if not target.is_relative_to(SNAPSHOTS_DIR) or not target.is_file():
        raise HTTPException(status_code=404, detail="Snapshot not found")
    log_access(role, filename, request)
    return FileResponse(target, media_type="image/jpeg")


@app.get("/api/roi", dependencies=[Depends(require_reader)])
def get_roi() -> dict[str, float]:
    if not ROI_PATH.is_file():
        raise HTTPException(status_code=404, detail="ROI config not found")
    data = json.loads(ROI_PATH.read_text(encoding="utf-8"))
    validated = RoiConfig(**data)
    return validated.model_dump()


@app.put("/api/roi")
def update_roi(payload: RoiConfig, request: Request, role: str = Depends(require_admin)) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "unknown"
    new_data = payload.model_dump()

    tmp_path = ROI_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(new_data, indent=2), encoding="utf-8")
    os.replace(tmp_path, ROI_PATH)

    with get_db_connection() as conn:
        ensure_audit_table(conn)
        conn.execute(
            """
            INSERT INTO Audit_Log (actor_role, action, target, details, client_ip)
            VALUES (?, 'UPDATE', 'roi_config.json', ?, ?)
            """,
            (role, json.dumps(new_data), client_ip),
        )
        conn.commit()

    return {"status": "updated", "roi": new_data}