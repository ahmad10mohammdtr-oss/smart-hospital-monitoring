"""
db_report.py - يطبع مكان قاعدة البيانات وعدد صفوف كل جدول وآخر السجلات.
شغّله:  python db_report.py   لتتأكد مما كتبه البرنامج فعلاً (مفيد لتشخيص "القراءة الخاطئة").
"""
import config
from modules.database_manager import DatabaseManager


def main():
    print(f"مسار القاعدة المتوقع: {config.DB_PATH}")
    if not config.DB_PATH.exists():
        print("الملف غير موجود: لم يشغَّل البرنامج بعد، أو أن القاعدة القديمة في مجلد آخر.")
        return
    db = DatabaseManager()
    for table in ("Patients", "Vitals_Log", "Alerts"):
        print(f"{table}: {db.count_rows(table)} صف")
    print("\nآخر 5 تنبيهات:")
    for row in db.get_recent_alerts(5):
        print("  ", row)
    print("\nآخر 5 قراءات حيوية:")
    for row in db.get_recent_vitals(5):
        print("  ", row)
    db.close()


if __name__ == "__main__":
    main()
