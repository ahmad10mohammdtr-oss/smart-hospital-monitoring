"""
voice_alerts.py - الاستماع لنداءات الاستغاثة في خيط مستقل.

التغييرات: يستخدم قاعدة البيانات ومدير التنبيهات المشتركين (بدل اتصال ثالث بالقاعدة)،
ويتعامل مع غياب الميكروفون دون أن يموت الخيط بصمت، ويطبّع الحروف العربية
(أ إ آ -> ا) حتى لا تفشل المطابقة بسبب اختلاف الهمزة.

ملاحظة: recognize_google يرسل الصوت إلى خوادم Google (يحتاج إنترنت). في مشروع
مستشفى يُذكر هذا في التقرير كقيد خصوصية؛ البديل غير المتصل: مكتبة Vosk.
"""
import threading
import time

import json, queue
import sounddevice as sd
from vosk import Model, KaldiRecognizer

import config


def _normalize(text):
    """توحيد الهمزات والحروف المتقاربة قبل المقارنة."""
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(src, dst)
    return text.lower()


class VoiceAlertSystem:
    def __init__(self, alerts):
        self.alerts = alerts
        words = ["مساعدة", "ساعدوني", "طوارئ", "النجدة", "انقذوني", "ألحقوني", "أريد طبيب"]
        
        self.emergency_words = [_normalize(w) for w in words]
        self.is_running = True
        threading.Thread(target=self.listen_for_help, daemon=True).start()

    def stop(self):
        self.is_running = False

    def listen_for_help(self):
        try:
            rec = KaldiRecognizer(Model(str(config.VOSK_MODEL_PATH)), 16000)
            q = queue.Queue()
            with sd.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16", channels=1,
                                   callback=lambda d, *_: q.put(bytes(d))):
                print("[نظام الصوت] جاهز ويستمع...")
                while self.is_running:
                    try:
                        data = q.get(timeout=1)
                    except queue.Empty:
                        continue
                    if rec.AcceptWaveform(data):
                        text = _normalize(json.loads(rec.Result())["text"])
                        if any(f" {word} " in f" {text} " for word in self.emergency_words):
                            print(f"[تنبيه حرج] نداء استغاثة صوتي: {text}")
                            self.alerts.trigger_voice(text)
        except Exception as e:
            print(f"[نظام الصوت] تعطل الاستماع: {e}")