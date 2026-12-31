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
    "noni", ROOT / "Noni_AI_Desktop_3.2.py")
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
