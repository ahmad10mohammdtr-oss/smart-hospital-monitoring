"""
database_manager.py - قاعدة بيانات SQLite باتصال واحد مشترك وآمن بين الخيوط.

أخطاء النسخة السابقة التي عولجت هنا:
  1) كل وحدة كانت تنشئ DatabaseManager خاصاً بها (اتصالان على نفس الملف) ومؤشر cursor
     واحد يُستخدم من خيوط متعددة => تعارض و "database is locked".
  2) المسار نسبي => ملف قاعدة مختلف في كل مجلد تشغيل (غالباً سبب "لا تقرأ بشكل صحيح").
  3) log_vital و Patients لم تكن تُستدعى أبداً => الجداول فارغة.
  4) فشل الاتصال كان يترك self.conn غير معرّف فتنهار بقية الدوال.
"""
import datetime
import sqlite3
import threading

import config

_ALLOWED_TABLES = ("Patients", "Vitals_Log", "Alerts")


class DatabaseManager:
    def __init__(self, db_path=config.DB_PATH):
        self.db_path = str(db_path)
        self.conn = None
        # قفل واحد يحمي الاتصال المشترك: أي خيط يكتب/يقرأ يمرّ عبره.
        self._lock = threading.Lock()
        try:
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA journal_mode=WAL")
            self._create_tables()
            print(f"[DB] تم تهيئة قاعدة البيانات: {self.db_path}")
        except sqlite3.Error as e:
            self.conn = None
            print(f"[DB] خطأ في تهيئة قاعدة البيانات: {e}")

    # ------------------------------------------------------------------
    # أدوات داخلية
    # ------------------------------------------------------------------
    @staticmethod
    def _now():
        # صيغة ISO موحدة تسمح بالترتيب والمقارنة النصية الصحيحة
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _create_tables(self):
        # "with self.conn" يعمل commit عند النجاح و rollback عند الخطأ تلقائياً
        with self._lock, self.conn:
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS Patients ("
                "track_id INTEGER PRIMARY KEY, patient_name TEXT)")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS Vitals_Log ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, track_id INTEGER, "
                "temperature REAL, posture TEXT, timestamp TEXT NOT NULL)")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS Alerts ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, track_id INTEGER, "
                "alert_type TEXT NOT NULL, snapshot_path TEXT, timestamp TEXT NOT NULL)")
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_vitals_ts ON Vitals_Log(timestamp)")
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_alerts_ts ON Alerts(timestamp)")
            
            for table in ("Vitals_Log", "Alerts"):
                cols = [r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")]
                if "bed_id" not in cols:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN bed_id TEXT")  

    def _write(self, sql, params=()):
        if self.conn is None:
            return False
        try:
            with self._lock, self.conn:
                self.conn.execute(sql, params)
            return True
        except sqlite3.Error as e:
            print(f"[DB] خطأ في الكتابة: {e}")
            return False

    def _read(self, sql, params=()):
        if self.conn is None:
            return []
        try:
            with self._lock:
                rows = self.conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        except sqlite3.Error as e:
            print(f"[DB] خطأ في القراءة: {e}")
            return []

    # ------------------------------------------------------------------
    # الكتابة
    # ------------------------------------------------------------------
    def ensure_patient(self, track_id):
        """يضيف المريض إلى جدول Patients إن لم يكن موجوداً (لا يكرر)."""
        return self._write(
            "INSERT OR IGNORE INTO Patients (track_id, patient_name) VALUES (?, ?)",
            (track_id, f"Patient {track_id}"))

    def log_vital(self, track_id, temperature, posture, bed_id=config.BED_ID):
        try:
            temp = float(temperature) if temperature is not None else None
        except (TypeError, ValueError):
            temp = None
        if track_id is not None:
            self.ensure_patient(track_id)
        return self._write(
            "INSERT INTO Vitals_Log (track_id, temperature, posture, timestamp, bed_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (track_id, temp, posture, self._now(), bed_id))

    def log_alert(self, track_id, alert_type, snapshot_path=None, bed_id=config.BED_ID):
        return self._write(
            "INSERT INTO Alerts (track_id, alert_type, snapshot_path, timestamp, bed_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (track_id, alert_type, snapshot_path, self._now(), bed_id))

    # ------------------------------------------------------------------
    # القراءة (لم تكن موجودة إطلاقاً في النسخة السابقة)
    # ------------------------------------------------------------------
    def get_recent_alerts(self, limit=20):
        return self._read("SELECT * FROM Alerts ORDER BY id DESC LIMIT ?", (int(limit),))

    def get_recent_vitals(self, limit=20):
        return self._read("SELECT * FROM Vitals_Log ORDER BY id DESC LIMIT ?", (int(limit),))

    def count_rows(self, table):
        if table not in _ALLOWED_TABLES:  # قائمة بيضاء: اسم الجدول لا يُمرَّر كمعامل SQL
            raise ValueError(f"جدول غير معروف: {table}")
        rows = self._read(f"SELECT COUNT(*) AS n FROM {table}")
        return rows[0]["n"] if rows else 0

    def close(self):
        if self.conn is not None:
            try:
                with self._lock:
                    self.conn.close()
            except sqlite3.Error as e:
                print(f"[DB] خطأ عند الإغلاق: {e}")
            self.conn = None
