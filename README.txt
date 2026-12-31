# Noni AI Desktop 3.1

## التثبيت
```bash
py -m pip install PySide6 SpeechRecognition PyAudio pyttsx3
```

## التشغيل
```bash
py Noni_AI_Desktop_3.1.py
```

## الذكاء الاصطناعي الاختياري
من صفحة الإعدادات فعّل خيار الذكاء الاصطناعي وأدخل:
- API endpoint المتوافق مع OpenAI Chat Completions
- اسم الموديل
- مفتاح API

إذا لم تفعّل هذه الميزة، تظل الأوامر المحلية والبحث الصوتي متاحين.
مفتاح API يُحفظ في مخزن النظام إذا ثبّتَّ مكتبة keyring، وإلا فكنص في config.json؛ لا تشارك الملف.

التعرف الصوتي عبر Google يحتاج الإنترنت. البرنامج لا ينفذ أوامر shell عشوائية.

## اختياري: حماية مفتاح API
```bash
py -m pip install keyring
```

## ملاحظة عند الترقية من 3.0
ضع ملف 3.1 في نفس المجلد لتبقى أوامرك وإعداداتك.
