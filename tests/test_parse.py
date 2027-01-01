# -*- coding: utf-8 -*-
"""اختبارات صغيرة لفهم الأوامر وتوحيد العربي — بدون واجهة."""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("NONI_DATA_DIR", tempfile.mkdtemp(prefix="noni-test-"))
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "noni", ROOT / "Noni_AI_Desktop_3.3.py")
noni = importlib.util.module_from_spec(spec)
sys.modules["noni"] = noni
spec.loader.exec_module(noni)

CMDS = dict(noni.DEFAULT_COMMANDS)


def test_norm():
    assert noni.norm("إفتحي اليوتيوب!") == "افتحي اليوتيوب"
    assert noni.norm("الآلة الحاسبة") == "الاله الحاسبه"


def test_open_site_and_app():
    assert noni.parse_command("يا نوني افتحي يوتيوب لو سمحت", CMDS)[0] in {"saved", "url"}
    assert noni.parse_command("افتح فيسبوك", {}) == ("url", "https://www.facebook.com")
    assert noni.parse_command("افتح الاعدادات", {}) == ("app", "ms-settings:")
    assert noni.parse_command("افتح هذا الكمبيوتر", {}) == ("app", "thispc")
    assert noni.parse_command("افتح الحاسبة", {}) == ("app", "calc.exe")


def test_system_commands():
    assert noni.parse_command("علي الصوت", {})[0] == "volume_up"
    assert noni.parse_command("وطي الصوت", {})[0] == "volume_down"
    assert noni.parse_command("اكتم الصوت", {})[0] == "mute"
    assert noni.parse_command("اقفل الشاشة", {})[0] == "lock"
    assert noni.parse_command("اغلق برنامج المفكرة", {}) == ("close_app", "notepad.exe")
    # برنامج غير معروف لا يُغلق
    assert noni.parse_command("اغلق برنامج غريب", {})[0] != "close_app"


def test_search_and_play():
    assert noni.parse_command("شغل فيلم آيرون مان", {}) == ("play", "آيرون مان")
    assert noni.parse_command("ابحث عن مجلد الصور", {})[0] == "search_folder"
    assert noni.parse_command("افتح القرص D", {}) == ("drive", "d")


def test_saved_and_synonym():
    cmds = {"شغل يوتيوب": {"type": "url", "target": "https://www.youtube.com"}}
    assert noni.parse_command("شغل يوتيوب", cmds) == ("saved", "شغل يوتيوب")


def test_fuzzy_score():
    worker = noni.SearchWorker("ايرون مان", [], [])
    assert worker.score("Iron Man 2008.mkv") >= 0  # لا ينهار مع الإنجليزي
    assert worker.score("ايرون مان.mkv") == 1.0
    assert worker.score("فيلم اخر تماما.mkv") < 0.62


def test_smart_roots_not_full_disks():
    roots = noni.smart_search_roots()
    assert roots and all(r not in ("C:\\", "D:\\") for r in roots)


def test_article_al_sites():
    # المشكلة الأصلية: «افتح اليوتيوب» لم تكن تُفهم
    assert noni.parse_command("افتح اليوتيوب", {}) == ("url", "https://www.youtube.com")
    assert noni.parse_command("افتح يوتيوب", {}) == ("url", "https://www.youtube.com")
    sites = {
        "اليوتيوب": "https://www.youtube.com",
        "الجوجل": "https://www.google.com",
        "الفيسبوك": "https://www.facebook.com",
        "الواتساب": "https://web.whatsapp.com",
        "الجيميل": "https://mail.google.com",
        "الانستجرام": "https://www.instagram.com",
        "التويتر": "https://x.com",
        "الاكس": "https://x.com",
        "التيك توك": "https://www.tiktok.com",
        "الويكيبيديا": "https://ar.wikipedia.org",
        "النتفليكس": "https://www.netflix.com",
        "الامازون": "https://www.amazon.eg",
        "الخرائط": "https://maps.google.com",
        "خرائط الجوجل": "https://maps.google.com",
    }
    for name, url in sites.items():
        assert noni.parse_command(f"افتح {name}", {}) == ("url", url), name
        assert noni.parse_command(f"شغل {name}", {}) == ("url", url), name
        assert noni.parse_command(f"روح {name}", {}) == ("url", url), name


def test_article_al_apps_and_folders():
    apps = {
        "الكروم": "chrome.exe", "الجوجل كروم": "chrome.exe",
        "الايدج": "msedge.exe", "المفكرة": "notepad.exe",
        "مفكرة": "notepad.exe", "الحاسبة": "calc.exe",
        "الآلة الحاسبة": "calc.exe", "الة حاسبة": "calc.exe",
        "الرسام": "mspaint.exe", "مدير المهام": "taskmgr.exe",
        "الإعدادات": "ms-settings:", "اعدادات": "ms-settings:",
        "هذا الكمبيوتر": "thispc", "الكمبيوتر": "thispc",
        "مستكشف الملفات": "explorer.exe", "الملفات": "explorer.exe",
        "الوورد": "winword.exe", "الإكسل": "excel.exe",
        "الباوربوينت": "powerpnt.exe",
    }
    for name, target in apps.items():
        assert noni.parse_command(f"افتح {name}", {}) == ("app", target), name
    for name in ("التنزيلات", "تنزيلات", "مجلد التنزيلات"):
        kind, target = noni.parse_command(f"افتح {name}", {})
        assert kind == "folder" and target.endswith("Downloads"), name
    kind, target = noni.parse_command("افتح سطح المكتب", {})
    assert kind == "folder" and target.endswith("Desktop")


def test_verb_and_spelling_variants():
    yt = ("url", "https://www.youtube.com")
    for phrase in (
        "افتح اليوتوب", "افتحي اليوتيوب", "شغلي اليوتيوب", "روحي لليوتيوب",
        "روح على اليوتيوب", "افتح لي اليوتيوب", "افتح موقع اليوتيوب",
        "يا نوني افتح بقى اليوتيوب لو سمحت", "ادخل اليوتيوب",
        "اليوتيوب", "يوتيوب",
    ):
        assert noni.parse_command(phrase, {}) == yt, phrase
    assert noni.parse_command("افتح الغوغل", {})[1] == "https://www.google.com"
    assert noni.parse_command("افتح الفيس", {})[1] == "https://www.facebook.com"
    assert noni.parse_command("افتح الواتس", {})[1] == "https://web.whatsapp.com"
    assert noni.parse_command("افتح الانستغرام", {})[1] == "https://www.instagram.com"
    assert noni.parse_command("افتح التيكتوك", {})[1] == "https://www.tiktok.com"
    # شغل فيلم تفضل تشغيل وسائط، مش موقع
    assert noni.parse_command("شغل الفيلم آيرون مان", {}) == ("play", "آيرون مان")
    # إغلاق بـ«ال»
    assert noni.parse_command("اغلق الكروم", {}) == ("close_app", "chrome.exe")
    assert noni.parse_command("اقفل برنامج الكروم", {}) == ("close_app", "chrome.exe")


def test_saved_command_article_variants():
    cmds = {"افتح يوتيوب": {"type": "url", "target": "https://www.youtube.com"}}
    assert noni.parse_command("افتح اليوتيوب", cmds) == ("saved", "افتح يوتيوب")
    assert noni.parse_command("شغل اليوتوب", cmds) == ("saved", "افتح يوتيوب")
    # الأوامر الافتراضية المحفوظة تشتغل بـ«ال» كمان
    assert noni.parse_command("افتح اليوتيوب", CMDS)[0] == "saved"


def test_canonical_word():
    assert noni.canonical_word("اليوتيوب") == "يوتيوب"
    assert noni.canonical_word("والفيسبوك") == "فيسبوك"
    assert noni.canonical_word("لليوتيوب") == "يوتيوب"
    assert noni.canonical_word("الله") == "الله"  # استثناء لا يُحذف
    assert noni.canonical_phrase("افتح اليوتيوب") == "افتح يوتيوب"


def test_chat_scroll_logic():
    """add_chat تنزّل لآخر رسالة فورًا وتجدول نزولًا بعد التخطيط."""
    calls = {"set": [], "timers": []}

    class FakeBar:
        def maximum(self):
            return 500

        def setValue(self, value):
            calls["set"].append(value)

    class FakeCursor:
        def movePosition(self, _pos):
            calls["cursor_end"] = True

    class FakeDocument:
        def adjustSize(self):
            calls["adjusted"] = True

    class FakeChat:
        def append(self, _html):
            calls["appended"] = True

        def document(self):
            return FakeDocument()

        def textCursor(self):
            return FakeCursor()

        def setTextCursor(self, _cursor):
            pass

        def ensureCursorVisible(self):
            calls["visible"] = True

        def verticalScrollBar(self):
            return FakeBar()

    class FakeTimer:
        @staticmethod
        def singleShot(ms, fn):
            calls["timers"].append(ms)

    window = noni.NoniWindow.__new__(noni.NoniWindow)
    window.chat = FakeChat()
    window._chat_scroll_pending = False
    real_timer = noni.QTimer
    noni.QTimer = FakeTimer
    try:
        window.add_chat("أنت", "افتح اليوتيوب")
    finally:
        noni.QTimer = real_timer
    assert calls["appended"] and calls["cursor_end"] and calls["visible"]
    assert calls["set"] and calls["set"][-1] == 500  # نزل للآخر فورًا
    assert calls["timers"] == [0, 50]  # وبعد اكتمال التخطيط
