# -*- coding: utf-8 -*-
"""
Noni AI Desktop 3.1 — نسخة الملف الواحد
========================================
كل كود البرنامج في هذا الملف فقط. عند التشغيل تُنشأ تلقائيًا بجواره:
commands.json  - الأوامر التي تضيفها أو تتعلمها نوني
config.json    - الإعدادات
history.json   - سجل النشاط

التثبيت على Windows:
    py -m pip install PySide6 SpeechRecognition PyAudio pyttsx3

التشغيل:
    py Noni_AI_Desktop_3.1.py

ملاحظات:
- التعرف الصوتي الحالي يستخدم خدمة Google ويتطلب اتصالًا بالإنترنت.
- جودة النطق تعتمد على أصوات Windows المثبتة.
- "التعلم" هنا يعني حفظ أوامر وإجراءات تحددها أنت، وليس تدريب نموذج ذكاء اصطناعي.
- لا ينفذ البرنامج أوامر CMD أو PowerShell عشوائية.
- اختياري: py -m pip install keyring  (لحفظ مفتاح API في مخزن Windows الآمن).
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import threading
import unicodedata
import webbrowser
import subprocess
import urllib.request
import urllib.error
from difflib import SequenceMatcher
from pathlib import Path
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtGui import QFont, QAction
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton,
    QLineEdit, QTextEdit, QListWidget, QListWidgetItem, QStackedWidget,
    QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QDialog,
    QDialogButtonBox, QComboBox, QFileDialog, QMessageBox, QCheckBox,
    QSpinBox, QGroupBox, QSplitter, QStatusBar, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView
)

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

try:
    import keyring
except ImportError:
    keyring = None


APP_DIR = Path(__file__).resolve().parent
COMMANDS_PATH = APP_DIR / "commands.json"
CONFIG_PATH = APP_DIR / "config.json"
HISTORY_PATH = APP_DIR / "history.json"

DEFAULT_CONFIG = {
    "language": "ar-EG",
    "search_roots": ["C:\\", "D:\\"],
    "excluded_dirs": [
        "$Recycle.Bin", "System Volume Information", "Windows",
        "ProgramData", "AppData", "node_modules", ".git"
    ],
    "max_search_results": 100,
    "speech_timeout": 6,
    "phrase_time_limit": 10,
    "speak_replies": True,
    "confirm_before_open": True,
    "ai_enabled": False,
    "ai_base_url": "https://api.openai.com/v1/chat/completions",
    "ai_model": "gpt-4o-mini",
    "ai_api_key": "",
    "ai_timeout": 25
}

DEFAULT_COMMANDS = {
    "افتح يوتيوب": {"type": "url", "target": "https://www.youtube.com"},
    "افتحي يوتيوب": {"type": "url", "target": "https://www.youtube.com"},
    "افتح جوجل": {"type": "url", "target": "https://www.google.com"},
    "افتحي جوجل": {"type": "url", "target": "https://www.google.com"},
    "افتح المفكرة": {"type": "app", "target": "notepad.exe"},
    "افتحي المفكرة": {"type": "app", "target": "notepad.exe"},
    "افتح الآلة الحاسبة": {"type": "app", "target": "calc.exe"},
    "افتح التنزيلات": {"type": "folder", "target": str(Path.home() / "Downloads")},
    "افتح سطح المكتب": {"type": "folder", "target": str(Path.home() / "Desktop")}
}

MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".mpeg", ".mpg",
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".wma", ".webm"
}


def norm(value: str) -> str:
    value = unicodedata.normalize("NFKC", (value or "").strip().lower())
    value = re.sub(r"[\u0640\u064B-\u065F\u0670]", "", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    value = value.replace("ى", "ي").replace("ة", "ه")
    value = re.sub(r"[،,:;.!؟?\"'(){}\[\]]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


# ----------------------------------------------------------------------------
# فهم الأوامر المحلية (دوال بسيطة بدون واجهة، يسهل اختبارها)
# كل الكلمات هنا بالصيغة الناتجة عن norm()
# ----------------------------------------------------------------------------
def _words(*items):
    return {norm(item) for item in items}


OPEN_VERBS = _words("افتح", "افتحي", "اذهب", "اذهبي", "روح", "روحي")
PLAY_VERBS = _words("شغل", "شغلي")
SEARCH_VERBS = _words("ابحث", "ابحثي", "دور", "دوري")
FOLDER_WORDS = _words("مجلد", "المجلد", "فولدر", "الفولدر")
FILE_WORDS = _words("ملف", "الملف")
MEDIA_WORDS = _words("فيلم", "الفيلم", "اغنية", "الأغنية", "فيديو", "الفيديو")
DRIVE_WORDS = _words("القرص", "قرص", "درايف", "الدرايف", "بارتشن", "drive")
DRIVE_LETTERS = {"سي": "c", "دي": "d", "اي": "e", "اف": "f", "جي": "g"}
EXIT_COMMANDS = _words(
    "خروج", "ايقاف المساعد", "اغلق البرنامج", "اقفل البرنامج", "اقفلي البرنامج"
)
ADD_COMMANDS = _words(
    "اضيف امر", "اضف امر", "اضافه امر", "علميني امر", "تعلمي امر", "امر جديد"
)
LEADING_FILLERS = [norm(x).split() for x in (
    "يا نوني", "نوني", "من فضلك", "لو سمحت", "لو سمحتي", "ممكن"
)]
TRAILING_FILLERS = [norm(x).split() for x in (
    "يا نوني", "من فضلك", "لو سمحت", "لو سمحتي"
)]

APP_ALIASES = {norm(name): target for name, target in {
    "المفكرة": "notepad.exe", "notepad": "notepad.exe",
    "الحاسبة": "calc.exe", "الآلة الحاسبة": "calc.exe", "calculator": "calc.exe",
    "الرسام": "mspaint.exe", "paint": "mspaint.exe",
    "مدير المهام": "taskmgr.exe", "task manager": "taskmgr.exe",
}.items()}
SITE_ALIASES = {norm(name): url for name, url in {
    "يوتيوب": "https://www.youtube.com", "youtube": "https://www.youtube.com",
    "جوجل": "https://www.google.com", "google": "https://www.google.com",
}.items()}


def tokenize(text: str) -> list:
    """أزواج (الكلمة الأصلية، الكلمة الموحدة) بعد حذف عبارات المجاملة."""
    pairs = [(word, norm(word)) for word in (text or "").split()]
    pairs = [(word, key) for word, key in pairs if key]

    changed = True
    while changed:
        changed = False
        keys = [key for _, key in pairs]
        for filler in LEADING_FILLERS:
            if keys[:len(filler)] == filler:
                pairs, changed = pairs[len(filler):], True
                break
        else:
            for filler in TRAILING_FILLERS:
                if keys[-len(filler):] == filler:
                    pairs, changed = pairs[:-len(filler)], True
                    break
    return pairs


def command_key(text: str) -> str:
    """صيغة موحدة للمقارنة: "افتحي يوتيوب" و"افتح يوتيوب" تتساويان."""
    keys = norm(text).split()
    if keys:
        for feminine, base in (("افتحي", "افتح"), ("شغلي", "شغل"), ("ابحثي", "ابحث")):
            if keys[0] == feminine:
                keys[0] = base
    return " ".join(keys)


def find_saved_command(text: str, commands: dict) -> Optional[str]:
    wanted = command_key(" ".join(word for word, _ in tokenize(text)))
    if not wanted:
        return None
    exact = norm(text)
    for phrase in commands:
        if norm(phrase) == exact:
            return phrase
    for phrase in commands:
        if command_key(phrase) == wanted:
            return phrase
    return None


def parse_command(text: str, commands: dict):
    """يرجع (نوع_الإجراء، القيمة). النوع unknown يعني أن القواعد المحلية لم تفهمه."""
    pairs = tokenize(text)
    keys = [key for _, key in pairs]
    phrase = " ".join(keys)
    if not keys:
        return "none", ""
    if phrase in EXIT_COMMANDS:
        return "exit", ""
    saved = find_saved_command(text, commands)
    if saved is not None:
        return "saved", saved
    if phrase in ADD_COMMANDS:
        return "add", ""

    verb, rest = keys[0], pairs[1:]
    rest_keys = keys[1:]

    if verb in OPEN_VERBS or verb in DRIVE_WORDS:
        tail = keys if verb in DRIVE_WORDS else rest_keys
        if len(tail) == 2 and tail[0] in DRIVE_WORDS:
            letter = DRIVE_LETTERS.get(tail[1], tail[1])
            if re.fullmatch(r"[a-z]", letter):
                return "drive", letter
        if len(tail) == 1 and tail[0] in {"c", "d"}:
            return "drive", tail[0]

    def query_of(items):
        return " ".join(word for word, _ in items).strip()

    if verb in PLAY_VERBS:
        if rest and rest[0][1] in MEDIA_WORDS:
            rest = rest[1:]
        return "play", query_of(rest)

    if verb in SEARCH_VERBS and rest and rest[0][1] in {"عن", "علي"}:
        rest = rest[1:]
        folders = bool(rest) and rest[0][1] in FOLDER_WORDS
        if rest and rest[0][1] in FOLDER_WORDS | FILE_WORDS:
            rest = rest[1:]
        return ("search_folder" if folders else "search"), query_of(rest)

    if verb in OPEN_VERBS and rest:
        target = " ".join(rest_keys)
        if target in APP_ALIASES:
            return "app", APP_ALIASES[target]
        if target in SITE_ALIASES:
            return "url", SITE_ALIASES[target]
        folders = rest[0][1] in FOLDER_WORDS
        if rest[0][1] in FOLDER_WORDS | FILE_WORDS:
            rest = rest[1:]
        return ("open_folder" if folders else "open"), query_of(rest)

    return "unknown", phrase


# ----------------------------------------------------------------------------
# التخزين
# ----------------------------------------------------------------------------
LOAD_WARNINGS: list = []


def read_json(path: Path, default):
    fresh = json.loads(json.dumps(default, ensure_ascii=False))
    if not path.exists():
        write_json(path, fresh)
        return fresh
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, type(default)):
            raise ValueError("unexpected JSON type")
        return data
    except Exception:
        # لا نضيّع بيانات المستخدم: نحتفظ بنسخة من الملف التالف
        backup = path.with_name(f"{path.name}.bad-{datetime.now():%Y%m%d-%H%M%S}")
        os.replace(path, backup)
        write_json(path, fresh)
        LOAD_WARNINGS.append(
            f"تعذرت قراءة {path.name}، وحُفظت نسخة منه باسم {backup.name}."
        )
        return fresh


def write_json(path: Path, data):
    # الكتابة في ملف مؤقت ثم الاستبدال تمنع تلف الملف إذا انقطع التشغيل
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


KEYRING_SERVICE = "NoniAIDesktop"


def store_api_key(config: dict, key: str) -> bool:
    """يحفظ المفتاح في مخزن النظام إن أمكن. يرجع False إذا حُفظ كنص داخل config."""
    if keyring is not None:
        try:
            if key:
                keyring.set_password(KEYRING_SERVICE, "api_key", key)
            elif keyring.get_password(KEYRING_SERVICE, "api_key"):
                keyring.delete_password(KEYRING_SERVICE, "api_key")
            config["ai_api_key"] = ""
            return True
        except Exception:
            pass
    config["ai_api_key"] = key
    return False


def load_api_key(config: dict) -> str:
    plain = str(config.get("ai_api_key", "")).strip()
    if plain:
        return plain
    if keyring is not None:
        try:
            return keyring.get_password(KEYRING_SERVICE, "api_key") or ""
        except Exception:
            pass
    return ""


class SpeechOutput:
    def __init__(self):
        self.enabled = pyttsx3 is not None
        self.engine = None
        self.lock = threading.Lock()
        if self.enabled:
            try:
                self.engine = pyttsx3.init()
                self.engine.setProperty("rate", 165)
                self.engine.setProperty("volume", 1.0)
            except Exception:
                self.enabled = False

    def say(self, text: str):
        if not self.enabled or not self.engine:
            return
        def worker():
            with self.lock:
                try:
                    self.engine.say(text)
                    self.engine.runAndWait()
                except Exception:
                    pass
        threading.Thread(target=worker, daemon=True).start()


class ListenWorker(QThread):
    heard = Signal(str)
    status = Signal(str)
    failed = Signal(str)

    def __init__(self, language="ar-EG", timeout=6, phrase_limit=10):
        super().__init__()
        self.language = language
        self.timeout = timeout
        self.phrase_limit = phrase_limit

    def run(self):
        if sr is None:
            self.failed.emit("حزمة SpeechRecognition غير مثبتة.")
            return
        recognizer = sr.Recognizer()
        try:
            with sr.Microphone() as source:
                self.status.emit("أستمع إليك الآن...")
                recognizer.adjust_for_ambient_noise(source, duration=0.45)
                audio = recognizer.listen(
                    source, timeout=self.timeout,
                    phrase_time_limit=self.phrase_limit
                )
            self.status.emit("أحلل الكلام...")
            result = recognizer.recognize_google(audio, language=self.language)
            self.heard.emit(result)
        except sr.WaitTimeoutError:
            self.failed.emit("لم أسمع كلامًا. حاول مرة أخرى.")
        except sr.UnknownValueError:
            self.failed.emit("لم أتمكن من فهم الكلام.")
        except sr.RequestError:
            self.failed.emit("خدمة التعرف على الصوت غير متاحة. تحقق من الإنترنت.")
        except Exception as exc:
            self.failed.emit(f"تعذر استخدام الميكروفون: {exc}")


class SearchWorker(QThread):
    done = Signal(object, list)
    status = Signal(str)

    def __init__(self, query, roots, excluded, limit=100,
                 folders_only=False, media_only=False):
        super().__init__()
        self.query_text = query
        self.query = norm(query)
        self.roots = list(roots)
        self.excluded = {norm(x) for x in excluded}
        self.limit = limit
        self.folders_only = folders_only
        self.media_only = media_only
        self.play = False
        self.from_voice = False

    def run(self):
        found = []
        if self.query:
            self.search(found)
        if not self.isInterruptionRequested():
            self.done.emit(self, found)

    def search(self, found):
        for root_text in self.roots:
            root = Path(os.path.expandvars(root_text))
            if not root.exists():
                continue
            self.status.emit(f"أبحث داخل {root} ...")
            for current, dirs, files in os.walk(root, topdown=True):
                if self.isInterruptionRequested():
                    return
                dirs[:] = [
                    d for d in dirs
                    if norm(d) not in self.excluded and not d.startswith("$")
                ]
                names = []
                if not self.folders_only:
                    names += [
                        f for f in files
                        if not self.media_only
                        or Path(f).suffix.lower() in MEDIA_EXTENSIONS
                    ]
                if not self.media_only:
                    names += dirs
                for name in names:
                    if self.query in norm(name):
                        found.append(str(Path(current) / name))
                        if len(found) >= self.limit:
                            return


class AIIntentWorker(QThread):
    """Optional cloud intent parser. It can only return a constrained JSON intent."""
    finished_intent = Signal(dict)
    failed = Signal(str)

    def __init__(self, text, base_url, model, api_key, timeout=25):
        super().__init__()
        self.user_text = text
        self.base_url = base_url.strip()
        self.model = model.strip()
        self.api_key = api_key.strip()
        self.timeout = int(timeout)

    def run(self):
        system_prompt = (
            "You are an intent parser for a Windows desktop assistant. "
            "Return ONLY valid JSON with keys intent, query, drive, reply. "
            "Allowed intent values: search_file, search_folder, play_media, "
            "open_url, open_app, open_drive, chat, unknown. "
            "Never return shell commands, code, paths to execute, or destructive actions. "
            "For open_url only return a normal public https URL in query. "
            "For open_app, query must be a common app name, not a command line. "
            "For open_drive, drive must be one letter A-Z. "
            "For search/play intents, query is only the requested name. "
            "For chat, reply is a short Arabic answer. "
            "If unclear, use unknown. User language is usually Egyptian Arabic."
        )
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": self.user_text}
            ],
            "response_format": {"type": "json_object"}
        }
        try:
            data = json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                self.base_url,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.api_key}"
                },
                method="POST"
            )
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
            result = json.loads(raw)
            content = result["choices"][0]["message"]["content"]
            intent = json.loads(content)
            if not isinstance(intent, dict):
                raise ValueError("AI response is not a JSON object")
            allowed = {
                "search_file", "search_folder", "play_media", "open_url",
                "open_app", "open_drive", "chat", "unknown"
            }
            if intent.get("intent") not in allowed:
                intent = {"intent": "unknown"}
            self.finished_intent.emit(intent)
        except Exception as exc:
            self.failed.emit(str(exc))


class AddCommandDialog(QDialog):
    def __init__(self, parent=None, initial_phrase=""):
        super().__init__(parent)
        self.setWindowTitle("إضافة أمر جديد")
        self.setMinimumWidth(480)
        self.setLayoutDirection(Qt.RightToLeft)
        layout = QFormLayout(self)

        self.phrase = QLineEdit(initial_phrase)
        self.phrase.setPlaceholderText("مثال: افتح برنامج التصميم")
        self.kind = QComboBox()
        self.kind.addItem("موقع إلكتروني", "url")
        self.kind.addItem("برنامج", "app")
        self.kind.addItem("مجلد", "folder")
        self.kind.addItem("ملف", "file")
        self.target = QLineEdit()
        self.target.setPlaceholderText("المسار أو رابط الموقع")
        browse = QPushButton("استعراض...")
        browse.clicked.connect(self.browse_target)

        target_row = QHBoxLayout()
        target_row.addWidget(self.target)
        target_row.addWidget(browse)
        target_wrap = QWidget()
        target_wrap.setLayout(target_row)

        layout.addRow("عبارة الأمر:", self.phrase)
        layout.addRow("نوع الإجراء:", self.kind)
        layout.addRow("الهدف:", target_wrap)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def browse_target(self):
        kind = self.kind.currentData()
        if kind == "folder":
            value = QFileDialog.getExistingDirectory(self, "اختر المجلد")
        elif kind == "file":
            value, _ = QFileDialog.getOpenFileName(self, "اختر الملف")
        elif kind == "app":
            value, _ = QFileDialog.getOpenFileName(
                self, "اختر البرنامج", "", "Programs (*.exe);;All files (*.*)"
            )
        else:
            value = ""
        if value:
            self.target.setText(value)

    def data(self):
        return norm(self.phrase.text()), self.kind.currentData(), self.target.text().strip()


class NoniWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Noni AI Desktop 3.1")
        self.resize(1180, 760)
        self.setMinimumSize(900, 600)
        self.setLayoutDirection(Qt.RightToLeft)

        self.config = {**DEFAULT_CONFIG, **read_json(CONFIG_PATH, DEFAULT_CONFIG)}
        self.commands = read_json(COMMANDS_PATH, DEFAULT_COMMANDS)
        self.history = read_json(HISTORY_PATH, [])
        self.speaker = SpeechOutput()
        self.listen_worker = None
        self.search_worker = None
        self.workers = set()  # نحتفظ بكل بحث حتى ينتهي خيطه
        self.pending_local = None
        self.ai_worker = None
        self.pending_ai_text = None
        self.current_results = []

        self.build_ui()
        self.apply_style()
        self.refresh_commands()
        self.refresh_history()
        self.refresh_stats()
        self.statusBar().showMessage("جاهزة. اضغط زر الميكروفون أو اكتب أمرًا.")
        for warning in LOAD_WARNINGS:
            self.add_chat("النظام", warning)
        plain_key = str(self.config.get("ai_api_key", "")).strip()
        if plain_key and store_api_key(self.config, plain_key):
            write_json(CONFIG_PATH, self.config)

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(10)

        brand = QLabel("✦  NONI AI")
        brand.setObjectName("Brand")
        side.addWidget(brand)
        sub = QLabel("مساعدك الشخصي للكمبيوتر")
        sub.setObjectName("Muted")
        side.addWidget(sub)
        side.addSpacing(20)

        self.nav_buttons = {}
        pages = [
            ("الرئيسية", "home"),
            ("الأوامر المحفوظة", "commands"),
            ("البحث في الملفات", "search"),
            ("سجل النشاط", "history"),
            ("الإعدادات", "settings")
        ]
        for label, key in pages:
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda checked=False, k=key: self.show_page(k))
            side.addWidget(button)
            self.nav_buttons[key] = button

        side.addStretch()
        self.mic_state = QLabel("●  المساعد متوقف عن الاستماع")
        self.mic_state.setObjectName("Muted")
        side.addWidget(self.mic_state)
        root.addWidget(sidebar)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(26, 22, 26, 20)
        right_layout.setSpacing(16)
        root.addWidget(right, 1)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        self.page_title = QLabel("مرحبًا، أنا نوني")
        self.page_title.setObjectName("PageTitle")
        self.page_subtitle = QLabel("كيف أستطيع مساعدتك اليوم؟")
        self.page_subtitle.setObjectName("Muted")
        title_box.addWidget(self.page_title)
        title_box.addWidget(self.page_subtitle)
        header.addLayout(title_box)
        header.addStretch()
        self.header_mic = QPushButton("🎙  تحدثي معي")
        self.header_mic.setObjectName("PrimaryButton")
        self.header_mic.clicked.connect(self.start_listening)
        header.addWidget(self.header_mic)
        right_layout.addLayout(header)

        self.pages = QStackedWidget()
        right_layout.addWidget(self.pages, 1)

        self.page_home = self.make_home_page()
        self.page_commands = self.make_commands_page()
        self.page_search = self.make_search_page()
        self.page_history = self.make_history_page()
        self.page_settings = self.make_settings_page()

        for page in [
            self.page_home, self.page_commands, self.page_search,
            self.page_history, self.page_settings
        ]:
            self.pages.addWidget(page)

        self.page_map = {
            "home": (0, "مرحبًا، أنا نوني", "تحدث معي أو اكتب الأمر الذي تريد تنفيذه."),
            "commands": (1, "الأوامر المحفوظة", "أضف أو عدّل أو احذف أوامرك الشخصية."),
            "search": (2, "البحث في الكمبيوتر", "ابحث عن الملفات والمجلدات بالاسم أو جزء منه."),
            "history": (3, "سجل النشاط", "راجع الأوامر التي طلبتها ونتائج تنفيذها."),
            "settings": (4, "الإعدادات", "تحكم في الصوت والبحث وسلوك المساعد.")
        }

    def card(self, title, description):
        frame = QFrame()
        frame.setObjectName("Card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 16, 18, 16)
        t = QLabel(title)
        t.setObjectName("CardTitle")
        d = QLabel(description)
        d.setObjectName("Muted")
        d.setWordWrap(True)
        layout.addWidget(t)
        layout.addWidget(d)
        return frame

    def make_home_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        stats = QGridLayout()
        self.stat_commands = QLabel("0")
        self.stat_history = QLabel("0")
        self.stat_drives = QLabel("0")
        for col, (heading, value) in enumerate([
            ("الأوامر المتعلمة", self.stat_commands),
            ("عمليات مسجلة", self.stat_history),
            ("أقراص متاحة", self.stat_drives)
        ]):
            box = self.card(heading, "")
            box.layout().addWidget(value)
            value.setObjectName("StatValue")
            stats.addWidget(box, 0, col)
        layout.addLayout(stats)

        chat_card = QFrame()
        chat_card.setObjectName("Card")
        chat_layout = QVBoxLayout(chat_card)
        chat_layout.setContentsMargins(18, 16, 18, 16)
        chat_layout.addWidget(QLabel("المحادثة", objectName="CardTitle"))
        self.chat = QTextEdit()
        self.chat.setReadOnly(True)
        self.chat.setMinimumHeight(260)
        self.chat.setPlaceholderText("ستظهر هنا محادثتك مع نوني...")
        chat_layout.addWidget(self.chat)

        command_row = QHBoxLayout()
        self.command_input = QLineEdit()
        self.command_input.setPlaceholderText("اكتب أمرًا... مثال: افتحي القرص D")
        self.command_input.returnPressed.connect(self.submit_text_command)
        self.send_button = QPushButton("تنفيذ الأمر")
        self.send_button.setObjectName("PrimaryButton")
        self.send_button.clicked.connect(self.submit_text_command)
        self.listen_button = QPushButton("🎙 استماع")
        self.listen_button.clicked.connect(self.start_listening)
        command_row.addWidget(self.command_input, 1)
        command_row.addWidget(self.listen_button)
        command_row.addWidget(self.send_button)
        chat_layout.addLayout(command_row)
        layout.addWidget(chat_card, 1)

        quick = QHBoxLayout()
        for label, command in [
            ("يوتيوب", "افتح يوتيوب"),
            ("القرص D", "افتح القرص D"),
            ("التنزيلات", "افتح التنزيلات"),
            ("إضافة أمر", "__add__")
        ]:
            b = QPushButton(label)
            b.setObjectName("SecondaryButton")
            if command == "__add__":
                b.clicked.connect(self.add_command)
            else:
                b.clicked.connect(lambda checked=False, c=command: self.process_command(c))
            quick.addWidget(b)
        layout.addLayout(quick)
        return page

    def make_commands_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        toolbar = QHBoxLayout()
        self.command_filter = QLineEdit()
        self.command_filter.setPlaceholderText("ابحث في الأوامر...")
        self.command_filter.textChanged.connect(self.refresh_commands)
        add = QPushButton("+ إضافة أمر")
        add.setObjectName("PrimaryButton")
        add.clicked.connect(self.add_command)
        edit = QPushButton("تعديل")
        edit.clicked.connect(self.edit_command)
        delete = QPushButton("حذف")
        delete.clicked.connect(self.delete_command)
        toolbar.addWidget(self.command_filter, 1)
        toolbar.addWidget(add)
        toolbar.addWidget(edit)
        toolbar.addWidget(delete)
        layout.addLayout(toolbar)

        self.commands_table = QTableWidget(0, 3)
        self.commands_table.setHorizontalHeaderLabels(["عبارة الأمر", "النوع", "الهدف"])
        self.commands_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.commands_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.commands_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.commands_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.commands_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.commands_table)
        note = QLabel("يمكنك إضافة عدة عبارات مختلفة لنفس البرنامج، وتعديلها أو حذفها من هنا.")
        note.setObjectName("Muted")
        layout.addWidget(note)
        return page

    def make_search_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        box = self.card("البحث عن ملف أو مجلد", "البحث يتم داخل مسارات البحث المحددة في الإعدادات.")
        form = QVBoxLayout()
        row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("اسم الفيلم أو الملف أو المجلد...")
        self.search_input.returnPressed.connect(self.start_search)
        self.search_button = QPushButton("بحث")
        self.search_button.setObjectName("PrimaryButton")
        self.search_button.clicked.connect(self.start_search)
        row.addWidget(self.search_input, 1)
        row.addWidget(self.search_button)
        form.addLayout(row)
        self.folders_only = QCheckBox("البحث عن المجلدات فقط")
        form.addWidget(self.folders_only)
        box.layout().addLayout(form)
        layout.addWidget(box)
        self.results_list = QListWidget()
        self.results_list.itemDoubleClicked.connect(self.open_selected_result)
        layout.addWidget(self.results_list, 1)
        buttons = QHBoxLayout()
        open_btn = QPushButton("فتح المحدد")
        open_btn.clicked.connect(self.open_selected_result)
        play_btn = QPushButton("تشغيل كفيديو/صوت")
        play_btn.clicked.connect(lambda: self.open_selected_result(play=True))
        buttons.addWidget(open_btn)
        buttons.addWidget(play_btn)
        layout.addLayout(buttons)
        return page

    def make_history_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        clear = QPushButton("مسح السجل")
        clear.clicked.connect(self.clear_history)
        refresh = QPushButton("تحديث")
        refresh.clicked.connect(self.refresh_history)
        row.addWidget(QLabel("آخر العمليات"))
        row.addStretch()
        row.addWidget(refresh)
        row.addWidget(clear)
        layout.addLayout(row)
        self.history_list = QListWidget()
        layout.addWidget(self.history_list, 1)
        return page

    def make_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        group = QGroupBox("إعدادات الصوت")
        form = QFormLayout(group)
        self.language_combo = QComboBox()
        self.language_combo.addItem("العربية المصرية", "ar-EG")
        self.language_combo.addItem("العربية", "ar-SA")
        self.language_combo.addItem("English", "en-US")
        idx = self.language_combo.findData(self.config.get("language", "ar-EG"))
        self.language_combo.setCurrentIndex(max(0, idx))
        self.speak_check = QCheckBox("نوني تتحدث بصوت")
        self.speak_check.setChecked(self.config.get("speak_replies", True))
        self.confirm_check = QCheckBox("طلب تأكيد قبل فتح الملفات والمجلدات")
        self.confirm_check.setChecked(self.config.get("confirm_before_open", True))
        form.addRow("لغة التعرف على الكلام:", self.language_combo)
        form.addRow(self.speak_check)
        form.addRow(self.confirm_check)
        layout.addWidget(group)

        search_group = QGroupBox("مسارات البحث")
        sg = QVBoxLayout(search_group)
        self.roots_list = QListWidget()
        for root in self.config.get("search_roots", []):
            self.roots_list.addItem(root)
        root_buttons = QHBoxLayout()
        add_root = QPushButton("إضافة مسار")
        add_root.clicked.connect(self.add_search_root)
        remove_root = QPushButton("حذف المحدد")
        remove_root.clicked.connect(lambda: self.roots_list.takeItem(self.roots_list.currentRow())
                                    if self.roots_list.currentRow() >= 0 else None)
        root_buttons.addWidget(add_root)
        root_buttons.addWidget(remove_root)
        sg.addWidget(self.roots_list)
        sg.addLayout(root_buttons)
        layout.addWidget(search_group)

        ai_group = QGroupBox("الذكاء الاصطناعي السحابي (اختياري)")
        ai_form = QFormLayout(ai_group)
        self.ai_enabled_check = QCheckBox("تفعيل فهم الأوامر بالذكاء الاصطناعي")
        self.ai_enabled_check.setChecked(self.config.get("ai_enabled", False))
        self.ai_url_input = QLineEdit(self.config.get("ai_base_url", "https://api.openai.com/v1/chat/completions"))
        self.ai_model_input = QLineEdit(self.config.get("ai_model", "gpt-4o-mini"))
        self.ai_key_input = QLineEdit(load_api_key(self.config))
        self.ai_key_input.setEchoMode(QLineEdit.Password)
        self.ai_key_input.setPlaceholderText("ضع مفتاح API هنا — اختياري")
        ai_form.addRow(self.ai_enabled_check)
        ai_form.addRow("API endpoint:", self.ai_url_input)
        ai_form.addRow("Model:", self.ai_model_input)
        ai_form.addRow("API key:", self.ai_key_input)
        ai_note = QLabel("يُرسل نص الأمر فقط إلى مزود الخدمة عند تفعيل هذا الخيار. المفتاح يُحفظ في مخزن النظام إذا كانت مكتبة keyring مثبتة، وإلا فكنص في config.json؛ لا تشارك الملف.")
        ai_note.setObjectName("Muted")
        ai_note.setWordWrap(True)
        ai_form.addRow(ai_note)
        layout.addWidget(ai_group)

        save = QPushButton("حفظ الإعدادات")
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self.save_settings)
        layout.addWidget(save)
        layout.addStretch()
        return page

    def apply_style(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #111522; color: #edf1fb; font-family: 'Segoe UI'; font-size: 10.5pt; }
            #Sidebar { background: #171d2d; border-left: 1px solid #273149; }
            #Brand { color: #a99aff; font-size: 21pt; font-weight: 800; }
            #PageTitle { font-size: 22pt; font-weight: 700; color: #f4f5ff; }
            #Muted { color: #9aa5bc; }
            #Card { background: #1b2335; border: 1px solid #2b3650; border-radius: 14px; }
            #CardTitle { font-size: 13pt; font-weight: 700; color: #f3f4ff; }
            #StatValue { font-size: 23pt; font-weight: 800; color: #a99aff; padding-top: 8px; }
            QPushButton { background: #28334a; border: 1px solid #3b4965; border-radius: 9px; padding: 9px 14px; color: #f4f5ff; }
            QPushButton:hover { background: #35435f; }
            #PrimaryButton { background: #7057d9; border: 1px solid #8c79ee; font-weight: 700; }
            #PrimaryButton:hover { background: #8069e8; }
            #SecondaryButton { background: #202a40; }
            #NavButton { text-align: right; padding: 12px; background: transparent; border: 0; }
            #NavButton:hover { background: #29334b; }
            QLineEdit, QTextEdit, QListWidget, QTableWidget, QComboBox, QSpinBox {
                background: #151c2b; border: 1px solid #35415b; border-radius: 8px;
                padding: 8px; selection-background-color: #7057d9;
            }
            QHeaderView::section { background: #252f45; padding: 8px; border: 0; }
            QGroupBox { border: 1px solid #35415b; border-radius: 10px; margin-top: 12px; padding: 12px; font-weight: 700; }
            QGroupBox::title { subcontrol-origin: margin; right: 12px; padding: 0 5px; }
            QCheckBox { spacing: 8px; }
            QStatusBar { background: #171d2d; color: #aeb8ce; }
        """)

    def show_page(self, key):
        index, title, subtitle = self.page_map[key]
        self.pages.setCurrentIndex(index)
        self.page_title.setText(title)
        self.page_subtitle.setText(subtitle)
        if key == "commands":
            self.refresh_commands()
        elif key == "history":
            self.refresh_history()

    def log(self, command, result):
        self.history.insert(0, {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "command": command,
            "result": result
        })
        self.history = self.history[:500]
        write_json(HISTORY_PATH, self.history)
        self.refresh_history()
        self.refresh_stats()

    def add_chat(self, who, message):
        safe = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.chat.append(f'<p><b>{who}:</b> {safe}</p>')

    def reply(self, message):
        self.add_chat("نوني", message)
        if self.config.get("speak_replies", True):
            self.speaker.say(message)
        self.statusBar().showMessage(message, 6000)

    def refresh_stats(self):
        self.stat_commands.setText(str(len(self.commands)))
        self.stat_history.setText(str(len(self.history)))
        drives = sum(1 for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{letter}:\\").exists())
        self.stat_drives.setText(str(drives))

    def refresh_commands(self):
        if not hasattr(self, "commands_table"):
            return
        query = norm(self.command_filter.text()) if hasattr(self, "command_filter") else ""
        self.commands_table.setRowCount(0)
        for phrase, item in sorted(self.commands.items()):
            if query and query not in norm(phrase):
                continue
            row = self.commands_table.rowCount()
            self.commands_table.insertRow(row)
            values = [phrase, item.get("type", ""), item.get("target", "")]
            for col, value in enumerate(values):
                self.commands_table.setItem(row, col, QTableWidgetItem(str(value)))
        self.refresh_stats()

    def selected_command_phrase(self):
        row = self.commands_table.currentRow()
        if row < 0:
            return None
        item = self.commands_table.item(row, 0)
        return item.text() if item else None

    def command_error(self, phrase, kind, target):
        if not phrase or not target:
            return "أدخل عبارة الأمر والهدف."
        if kind == "url" and not re.match(r"^https?://", target, re.I):
            return "يجب أن يبدأ الرابط بـ http:// أو https://"
        if kind in {"folder", "file"} and not Path(os.path.expandvars(target)).expanduser().exists():
            return "المسار الذي اخترته غير موجود."
        if kind == "app" and os.path.isabs(target) and not Path(target).exists():
            return "ملف البرنامج غير موجود."
        return None

    def save_command(self, dialog, old_phrase=None):
        phrase, kind, target = dialog.data()
        error = self.command_error(phrase, kind, target)
        if error:
            QMessageBox.warning(self, "تعذر الحفظ", error)
            return
        if phrase != old_phrase and phrase in self.commands:
            answer = QMessageBox.question(self, "أمر موجود", f"هل تريد استبدال الأمر: {phrase}؟")
            if answer != QMessageBox.Yes:
                return
        if old_phrase is not None:
            self.commands.pop(old_phrase, None)
        self.commands[phrase] = {"type": kind, "target": target}
        write_json(COMMANDS_PATH, self.commands)
        self.refresh_commands()
        self.reply(f"تم حفظ الأمر: {phrase}")

    def add_command(self, initial=""):
        # زر Qt قد يمرر قيمة منطقية بدل النص
        initial = initial if isinstance(initial, str) else ""
        dialog = AddCommandDialog(self, initial)
        if dialog.exec() == QDialog.Accepted:
            self.save_command(dialog)

    def edit_command(self):
        phrase = self.selected_command_phrase()
        if not phrase:
            QMessageBox.information(self, "اختيار أمر", "اختر أمرًا من الجدول أولًا.")
            return
        item = self.commands[phrase]
        dialog = AddCommandDialog(self, phrase)
        index = dialog.kind.findData(item.get("type"))
        dialog.kind.setCurrentIndex(max(0, index))
        dialog.target.setText(item.get("target", ""))
        if dialog.exec() == QDialog.Accepted:
            self.save_command(dialog, phrase)

    def delete_command(self):
        phrase = self.selected_command_phrase()
        if not phrase:
            return
        answer = QMessageBox.question(self, "تأكيد الحذف", f"هل تريد حذف الأمر: {phrase}؟")
        if answer == QMessageBox.Yes:
            self.commands.pop(phrase, None)
            write_json(COMMANDS_PATH, self.commands)
            self.refresh_commands()

    def start_listening(self):
        if self.listen_worker and self.listen_worker.isRunning():
            return
        self.listen_worker = ListenWorker(
            self.config.get("language", "ar-EG"),
            self.config.get("speech_timeout", 6),
            self.config.get("phrase_time_limit", 10)
        )
        self.listen_worker.status.connect(self.on_listen_status)
        self.listen_worker.heard.connect(self.on_heard)
        self.listen_worker.failed.connect(self.on_listen_failed)
        self.listen_worker.start()
        self.mic_state.setText("●  يستمع الآن")

    def on_listen_status(self, message):
        self.statusBar().showMessage(message)

    def on_heard(self, text):
        self.mic_state.setText("●  المساعد متوقف عن الاستماع")
        self.add_chat("أنت", text)
        self.process_command(text)

    def on_listen_failed(self, message):
        self.mic_state.setText("●  المساعد متوقف عن الاستماع")
        self.statusBar().showMessage(message, 7000)
        self.add_chat("النظام", message)

    def submit_text_command(self):
        text = self.command_input.text().strip()
        if not text:
            return
        self.command_input.clear()
        self.add_chat("أنت", text)
        self.process_command(text)

    def open_target(self, kind, target):
        try:
            if kind == "url":
                webbrowser.open(target)
            elif kind in {"folder", "file"}:
                path = Path(os.path.expandvars(target)).expanduser()
                if not path.exists():
                    return False, "المسار غير موجود."
                if self.config.get("confirm_before_open", True):
                    answer = QMessageBox.question(
                        self, "تأكيد الفتح", f"هل تريد فتح هذا المسار؟\n{path}"
                    )
                    if answer != QMessageBox.Yes:
                        return False, "تم إلغاء العملية."
                os.startfile(str(path))
            elif kind == "app":
                if os.path.isabs(target) and not Path(target).exists():
                    return False, "ملف البرنامج غير موجود."
                subprocess.Popen([target], shell=False)
            else:
                return False, "نوع الأمر غير مدعوم."
            return True, "تم تنفيذ الأمر."
        except Exception as exc:
            return False, f"تعذر التنفيذ: {exc}"

    def open_drive(self, letter):
        letter = letter.upper().replace(":", "")
        if not re.fullmatch(r"[A-Z]", letter):
            self.reply("اسم القرص غير صحيح.")
            return
        path = Path(f"{letter}:\\")
        if not path.exists():
            self.reply(f"القرص {letter} غير موجود.")
            return
        ok, message = self.open_target("folder", str(path))
        self.reply(message)
        self.log(f"فتح القرص {letter}", message)

    def launch_search(self, query, roots, folders_only=False, play=False, from_voice=False):
        if self.search_worker:
            self.search_worker.requestInterruption()  # إلغاء البحث السابق
        worker = SearchWorker(
            query, roots, self.config.get("excluded_dirs", []),
            self.config.get("max_search_results", 100),
            folders_only=folders_only, media_only=play
        )
        worker.play = play
        worker.from_voice = from_voice
        self.search_worker = worker
        self.workers.add(worker)
        worker.status.connect(self.statusBar().showMessage)
        worker.done.connect(self.on_search_done)
        worker.finished.connect(self.forget_finished_workers)
        self.search_button.setEnabled(False)
        worker.start()

    def forget_finished_workers(self):
        self.workers = {w for w in self.workers if not w.isFinished()}

    def start_search(self):
        query = self.search_input.text().strip()
        if not norm(query):
            return
        self.results_list.clear()
        roots = [self.roots_list.item(i).text() for i in range(self.roots_list.count())]
        self.launch_search(query, roots, folders_only=self.folders_only.isChecked())

    def on_search_done(self, worker, results):
        if worker is not self.search_worker:
            return  # نتيجة بحث قديم
        self.search_button.setEnabled(True)
        if worker.from_voice:
            self.handle_voice_search_results(results, worker.query_text, worker.play)
        else:
            self.show_search_results(results)

    def show_search_results(self, results):
        self.current_results = results
        self.results_list.clear()
        for result in results:
            self.results_list.addItem(result)
        self.statusBar().showMessage(f"انتهى البحث: {len(results)} نتيجة.")
        if not results:
            self.reply("لم أجد نتائج مطابقة.")

    def open_selected_result(self, item=None, play=False):
        selected = self.results_list.currentItem()
        if not selected:
            return
        path = Path(selected.text())
        if play and path.suffix.lower() not in MEDIA_EXTENSIONS:
            self.reply("الملف المحدد ليس ملف فيديو أو صوت معروفًا.")
            return
        ok, message = self.open_target("file" if path.is_file() else "folder", str(path))
        self.reply(message)
        self.log(f"فتح {path}", message)

    def search_and_open(self, query, folders_only=False, play=False):
        self.launch_search(
            query, self.config.get("search_roots", []),
            folders_only=folders_only, play=play, from_voice=True
        )

    def handle_voice_search_results(self, results, query, play):
        if not results:
            self.reply(f"لم أجد شيئًا باسم {query}.")
            self.log(query, "لا توجد نتائج")
            return
        self.current_results = results
        if len(results) == 1:
            path = Path(results[0])
            if play and path.suffix.lower() not in MEDIA_EXTENSIONS:
                self.reply("وجدت الملف لكنه ليس ملف فيديو أو صوت.")
                return
            ok, message = self.open_target("file" if path.is_file() else "folder", str(path))
            self.reply(message + f" ({path.name})")
            self.log(query, message)
            return
        self.show_page("search")
        self.results_list.clear()
        for result in results:
            self.results_list.addItem(result)
        self.reply(f"وجدت {len(results)} نتائج. اختر النتيجة المناسبة من قائمة البحث.")

    def ask_ai_to_parse(self, text):
        if self.ai_worker and self.ai_worker.isRunning():
            self.reply("أنا ما زلت أعالج الأمر السابق، انتظر لحظة.")
            return
        key = load_api_key(self.config)
        endpoint = self.config.get("ai_base_url", "").strip()
        model = self.config.get("ai_model", "").strip()
        if not key or not endpoint or not model:
            if self.pending_local:
                self.run_action(*self.pending_local, text)
                return
            self.reply("فعّل الذكاء الاصطناعي وأدخل عنوان الخدمة والموديل ومفتاح API من الإعدادات، أو استخدم الأوامر المحلية.")
            return
        self.pending_ai_text = text
        self.statusBar().showMessage("أحلل طلبك بالذكاء الاصطناعي...")
        self.ai_worker = AIIntentWorker(
            text, endpoint, model, key, self.config.get("ai_timeout", 25)
        )
        self.ai_worker.finished_intent.connect(self.on_ai_intent)
        self.ai_worker.failed.connect(self.on_ai_failed)
        self.ai_worker.start()

    def on_ai_failed(self, error):
        original = self.pending_ai_text or ""
        self.statusBar().showMessage("تعذر الاتصال بخدمة الذكاء الاصطناعي.", 7000)
        self.add_chat("النظام", "تعذر تحليل الأمر سحابيًا. سأحاول فهمه محليًا.")
        self.run_pending(original)

    def on_ai_intent(self, intent):
        original = self.pending_ai_text or ""
        kind = intent.get("intent", "unknown")
        query = str(intent.get("query", "")).strip()
        if kind == "open_drive":
            drive = str(intent.get("drive", "")).strip().upper()
            if re.fullmatch(r"[A-Z]", drive):
                self.open_drive(drive)
                return
        if kind == "search_file" and query:
            self.reply(f"أبحث عن الملف: {query}")
            self.search_and_open(query)
            return
        if kind == "search_folder" and query:
            self.reply(f"أبحث عن المجلد: {query}")
            self.search_and_open(query, folders_only=True)
            return
        if kind == "play_media" and query:
            self.reply(f"أبحث عن الوسائط لتشغيل: {query}")
            self.search_and_open(query, play=True)
            return
        if kind == "open_url" and re.match(r"^https://[A-Za-z0-9.-]+(?:/.*)?$", query):
            ok, message = self.open_target("url", query)
            self.reply(message)
            self.log(original, message)
            return
        if kind == "open_app" and norm(query) in APP_ALIASES:
            self.run_action("app", APP_ALIASES[norm(query)], original)
            return
        if kind == "chat" and intent.get("reply"):
            self.reply(str(intent["reply"])[:1200])
            self.log(original, "محادثة")
            return
        self.run_pending(original)

    def run_pending(self, original):
        """عند فشل الذكاء الاصطناعي ننفذ ما فهمته القواعد المحلية إن وجد."""
        if self.pending_local:
            self.run_action(*self.pending_local, original)
        else:
            self.process_local_fallback(original)

    def open_and_report(self, kind, target, command):
        ok, message = self.open_target(kind, target)
        self.reply(message)
        self.log(command, message)

    def process_local_fallback(self, text):
        words = norm(text).split()
        for name, url in SITE_ALIASES.items():
            if name in words:
                self.open_and_report("url", url, text)
                return
        for name, target in APP_ALIASES.items():
            if f" {name} " in f" {' '.join(words)} ":
                self.open_and_report("app", target, text)
                return
        # مطابقة تقريبية مع الأوامر المحفوظة، مع طلب تأكيد
        wanted = command_key(text)
        scored = [
            (SequenceMatcher(None, wanted, command_key(p)).ratio(), p)
            for p in self.commands
        ]
        score, phrase = max(scored, default=(0.0, None))
        if score >= 0.82:
            answer = QMessageBox.question(self, "تأكيد الأمر", f"هل تقصد: {phrase}؟")
            if answer == QMessageBox.Yes:
                self.run_action("saved", phrase, text)
                return
        self.reply("لم أتعرف على الطلب. جرّب صياغة أبسط، أو أضف العبارة إلى الأوامر المحفوظة.")

    def run_action(self, action, value, text):
        if action == "exit":
            self.reply("إلى اللقاء.")
            self.close()
        elif action == "add":
            self.add_command()
        elif action == "saved":
            item = self.commands.get(value, {})
            self.open_and_report(item.get("type"), item.get("target", ""), text)
        elif action == "drive":
            self.open_drive(value)
        elif action in {"app", "url"}:
            self.open_and_report(action, value, text)
        elif not norm(value):
            self.reply("قل أو اكتب الاسم الذي تريده.")
        elif action == "play":
            self.reply(f"أبحث عن {value} لتشغيله...")
            self.search_and_open(value, play=True)
        else:
            self.reply(f"أبحث عن {value}...")
            self.search_and_open(value, folders_only=action.endswith("folder"))

    def process_command(self, text):
        action, value = parse_command(text, self.commands)
        if action == "none":
            return
        self.pending_local = None
        use_ai = self.config.get("ai_enabled", False)
        # "افتح ..." العامة قد تكون برنامجًا أو موقعًا، فنسأل الذكاء الاصطناعي أولًا
        if use_ai and action in {"open", "unknown"}:
            if self.ai_worker and self.ai_worker.isRunning():
                self.reply("أنا ما زلت أعالج الأمر السابق، انتظر لحظة.")
                return
            if action == "open":
                self.pending_local = (action, value)
            self.ask_ai_to_parse(text)
        elif action == "unknown":
            self.process_local_fallback(text)
        else:
            self.run_action(action, value, text)

    def add_search_root(self):
        path = QFileDialog.getExistingDirectory(self, "اختر مسار البحث")
        if path:
            existing = [self.roots_list.item(i).text() for i in range(self.roots_list.count())]
            if path not in existing:
                self.roots_list.addItem(path)

    def save_settings(self):
        self.config["language"] = self.language_combo.currentData()
        self.config["speak_replies"] = self.speak_check.isChecked()
        self.config["confirm_before_open"] = self.confirm_check.isChecked()
        self.config["ai_enabled"] = self.ai_enabled_check.isChecked()
        self.config["ai_base_url"] = self.ai_url_input.text().strip()
        self.config["ai_model"] = self.ai_model_input.text().strip()
        secure = store_api_key(self.config, self.ai_key_input.text().strip())
        self.config["search_roots"] = [
            self.roots_list.item(i).text() for i in range(self.roots_list.count())
        ]
        write_json(CONFIG_PATH, self.config)
        self.reply("تم حفظ الإعدادات.")
        if not secure and self.config["ai_api_key"]:
            self.add_chat("النظام", "تنبيه: مفتاح API محفوظ كنص داخل config.json.")
        self.refresh_stats()

    def refresh_history(self):
        if not hasattr(self, "history_list"):
            return
        self.history_list.clear()
        for entry in self.history:
            label = f"{entry.get('time','')}  |  {entry.get('command','')}  →  {entry.get('result','')}"
            self.history_list.addItem(label)

    def clear_history(self):
        answer = QMessageBox.question(self, "تأكيد", "هل تريد مسح سجل النشاط بالكامل؟")
        if answer == QMessageBox.Yes:
            self.history = []
            write_json(HISTORY_PATH, self.history)
            self.refresh_history()
            self.refresh_stats()

    def closeEvent(self, event):
        for worker in list(self.workers):
            worker.requestInterruption()
        for worker in [*self.workers, self.listen_worker, self.ai_worker]:
            if worker and worker.isRunning() and not worker.wait(1200):
                worker.terminate()  # الاستماع والشبكة لا يمكن إيقافهما بلطف
                worker.wait(1000)
        event.accept()


def main():
    if os.name != "nt":
        print("هذا الإصدار مصمم لنظام Windows.")
    app = QApplication(sys.argv)
    app.setApplicationName("Noni AI Desktop 3.1")
    app.setFont(QFont("Segoe UI", 10))
    window = NoniWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
