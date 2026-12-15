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

import speech_recognition as sr

import config


def _normalize(text):
    """توحيد الهمزات والحروف المتقاربة قبل المقارنة."""
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(src, dst)
    return text.lower()


class VoiceAlertSystem:
    def __init__(self, alerts):
        self.alerts = alerts
        self.recognizer = sr.Recognizer()
        words = ["مساعدة", "طوارئ", "انقاذ", "دكتور", "طبيب", "ألحقوني", "help", "emergency"]
        self.emergency_words = [_normalize(w) for w in words]
        self.is_running = True
        threading.Thread(target=self.listen_for_help, daemon=True).start()

    def stop(self):
        self.is_running = False

    def listen_for_help(self):
        try:
            microphone = sr.Microphone()
        except (OSError, AttributeError) as e:
            print(f"[نظام الصوت] لا يوجد ميكروفون صالح، تم تعطيل الاستماع: {e}")
            return

        with microphone as source:
            print("[نظام الصوت] جاري معايرة الضوضاء المحيطة...")
            try:
                self.recognizer.adjust_for_ambient_noise(source, duration=2)
            except Exception as e:
                print(f"[نظام الصوت] فشلت المعايرة: {e}")
                return
            print("[نظام الصوت] جاهز ويستمع لنداءات الاستغاثة...")

            while self.is_running:
                try:
                    audio = self.recognizer.listen(source, timeout=1, phrase_time_limit=4)
                    text = _normalize(
                        self.recognizer.recognize_google(audio, language=config.VOICE_LANGUAGE))
                    if any(word in text for word in self.emergency_words):
                        print(f"[تنبيه حرج] نداء استغاثة صوتي: {text}")
                        self.alerts.trigger_voice(text)
                except (sr.WaitTimeoutError, sr.UnknownValueError):
                    continue
                except sr.RequestError as e:
                    print(f"[نظام الصوت] فقدان الاتصال بالإنترنت، إعادة المحاولة... ({e})")
                    time.sleep(5)
                except Exception as e:
                    print(f"[نظام الصوت] خطأ غير متوقع: {e}")
                    time.sleep(2)
