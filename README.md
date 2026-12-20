# smart-hospital-monitoring

Smart hospital patient monitoring system combining **YOLOv8-Pose** fall detection, multithreaded **voice SOS** detection, **SQLite** event logging with anti-spam cooldowns, an **Arduino Uno** hardware node (`LM35`, `LEDs`, active buzzer), and a **React + GSAP** dashboard — operating directly without a standalone backend server.

## Key Features

- **Fall Detection (`YOLOv8-Pose`):** Uses `yolov8n-pose.pt` with region and tracking modules (`roi_manager.py`, `vision_analyzer.py`, `fall_detector.py`) to detect potential fall events.
- **Multithreaded Voice SOS:** Listens for voice alerts in a background thread (`voice_alerts.py`) using `SpeechRecognition`.
- **SQLite Logging & Cooldown:** Stores alerts and events in SQLite (`database_manager.py`, `alert_manager.py`) with cooldown handling to prevent alert spam.
- **Hardware Alert Node:** Integrates with Arduino Uno (`hardware/` and `arduino_bridge.py`) using an `LM35` temperature sensor, `LEDs`, and an active buzzer.
- **Frontend Dashboard:** Built in `Dashboard Layout` with **React** and **GSAP**.

## Repository Structure

- `Dashboard Layout/` — Frontend dashboard interface (`React` + `GSAP`).
- `hardware/` — Arduino Uno hardware files and firmware.
- `python_app/` — Vision, voice SOS, SQLite database logging, and hardware bridge modules.

## Notes

- There is no standalone backend server in this architecture.
- Check serial port settings, pin wiring, and sensor calibration before running hardware tests.


#/run for dashbord :(cd "Dashboard Layout\smart-hospital"; npm run dev)
run for ()