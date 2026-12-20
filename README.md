# smart-hospital-monitoring

Smart hospital patient monitoring system combining **YOLOv8-Pose** fall detection, multithreaded **voice SOS** detection, **SQLite** event logging with anti-spam cooldowns, an **Arduino Uno** hardware node (`LM35`, `LEDs`, active buzzer), a **FastAPI** backend with token-based RBAC & audit logging, and a **React + GSAP** dashboard.

## Key Features
- **Fall Detection (`YOLOv8-Pose`):** Uses `yolov8n-pose.pt` with `roi_manager.py`, `vision_analyzer.py`, and `fall_detector.py`.
- **Multithreaded Voice SOS:** Background listener (`voice_alerts.py`) using `SpeechRecognition`.
- **API & Security (`FastAPI`):** Protected read/admin routes (`GET /api/roi`, `PUT /api/roi`), CORS allowlist, rate limiting, and `Audit_Log` recording in SQLite.
- **SQLite Logging & Cooldown:** Stores alerts and events in SQLite (`database_manager.py`, `alert_manager.py`) with cooldown handling to prevent alert spam.
- **Hardware Alert Node:** Arduino Uno (`hardware/` and `arduino_bridge.py`) with `LM35`, `LEDs`, and active buzzer.
- **Frontend Dashboard:** React + GSAP interface in `Dashboard Layout/smart-hospital/` wired to the API via `HospitalApiPanel.jsx` and `services/api.js`.

## Repository Structure
- `Dashboard Layout/smart-hospital/` — Frontend dashboard interface (`React` + `GSAP`) and `.env.example`.
- `hardware/` — Arduino Uno hardware files and firmware.
- `python_app/` — Vision, voice SOS, FastAPI server (`api_server.py`), SQLite logging, and hardware bridge.

## Environment Setup
Do **not** commit real `.env` files. Copy the templates and set strong random tokens locally:

```powershell
Copy-Item .env.example .env
Copy-Item "Dashboard Layout\smart-hospital\.env.example" "Dashboard Layout\smart-hospital\.env"