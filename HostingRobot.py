# -*- coding: utf-8 -*-
import ast
import atexit
from datetime import datetime
import html
import importlib.util
import logging
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
from threading import Lock, Thread
import time
import zipfile

from flask import Flask
import psutil
import telebot
from telebot import types

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

# --- Flask Keep Alive (For Render & UptimeRobot) ---
app = Flask(__name__)


@app.route("/", methods=["GET", "HEAD"])
def home():
    return "Owner Hosting Bot is Running 24/7!", 200


@app.route("/health", methods=["GET", "HEAD"])
def health():
    return "OK", 200


def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port, threaded=True, use_reloader=False)


def keep_alive():
    t = Thread(target=run_flask, daemon=True)
    t.start()
    logger.info("Flask Keep-Alive server started.")


# --- Configuration (From Environment Variables) ---
TOKEN = os.environ.get("BOT_TOKEN", "").strip()
OWNER_ID = int(os.environ.get("OWNER_ID", "8857400259"))
BACKUP_CHANNEL_RAW = os.environ.get("BACKUP_CHANNEL_ID", "-1004396996147").strip()
BACKUP_CHANNEL_ID = int(BACKUP_CHANNEL_RAW) if BACKUP_CHANNEL_RAW else None
AUTO_BACKUP_INTERVAL = 600  # প্রতি ১০ মিনিটে অটো ব্যাকআপ

if not TOKEN:
    logger.error("BOT_TOKEN পাওয়া যায়নি! Render Environment Variables-এ BOT_TOKEN সেট করুন।")
    sys.exit(1)

# Folder setup
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_BOTS_DIR = os.path.join(BASE_DIR, "upload_bots")
DATA_DIR = os.path.join(BASE_DIR, "inf")
BACKUPS_DIR = os.path.join(UPLOAD_BOTS_DIR, ".backups")
DATABASE_PATH = os.path.join(DATA_DIR, "bot_data.db")

os.makedirs(UPLOAD_BOTS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(BACKUPS_DIR, exist_ok=True)

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

# --- In-Memory State ---
DB_LOCK = Lock()
BACKUP_LOCK = Lock()
STATE_LOCK = Lock()
bot_scripts = {}      # key: file_id (int) -> process info dict
user_states = {}      # key: user_id (int) -> {"action": ..., ...}
pending_fixes = {}    # key: file_id (int) -> fixed code string
shutting_down = False
last_backup_msg_id = None

# --- Comprehensive Package Mapping ---
PACKAGE_MAP = {
    "telebot": "pyTelegramBotAPI",
    "telegram": "python-telegram-bot",
    "aiogram": "aiogram",
    "pyrogram": "pyrogram",
    "telethon": "telethon",
    "tgcrypto": "TgCrypto",
    "pyromod": "pyromod",
    "pil": "Pillow",
    "pillow": "Pillow",
    "matplotlib": "matplotlib",
    "pylab": "matplotlib",
    "numpy": "numpy",
    "pandas": "pandas",
    "qrcode": "qrcode",
    "segno": "segno",
    "emoji": "emoji",
    "gtts": "gTTS",
    "mutagen": "mutagen",
    "pydub": "pydub",
    "yt_dlp": "yt-dlp",
    "requests": "requests",
    "httpx": "httpx",
    "aiohttp": "aiohttp",
    "curl_cffi": "curl_cffi",
    "bs4": "beautifulsoup4",
    "beautifulsoup4": "beautifulsoup4",
    "lxml": "lxml",
    "html5lib": "html5lib",
    "flask": "Flask",
    "quart": "Quart",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "starlette": "starlette",
    "werkzeug": "Werkzeug",
    "jinja2": "Jinja2",
    "markupsafe": "MarkupSafe",
    "itsdangerous": "itsdangerous",
    "click": "click",
    "cloudscraper": "cloudscraper",
    "fake_useragent": "fake-useragent",
    "user_agent": "user-agent",
    "phonenumbers": "phonenumbers",
    "urllib3": "urllib3",
    "certifi": "certifi",
    "charset_normalizer": "charset-normalizer",
    "idna": "idna",
    "pymongo": "pymongo",
    "motor": "motor",
    "redis": "redis",
    "aiosqlite": "aiosqlite",
    "sqlalchemy": "SQLAlchemy",
    "tinydb": "tinydb",
    "psycopg2": "psycopg2-binary",
    "pymysql": "PyMySQL",
    "dotenv": "python-dotenv",
    "yaml": "PyYAML",
    "toml": "toml",
    "openpyxl": "openpyxl",
    "xlsxwriter": "XlsxWriter",
    "xlrd": "xlrd",
    "psutil": "psutil",
    "cryptography": "cryptography",
    "crypto": "pycryptodome",
    "cryptodome": "pycryptodomex",
    "nacl": "PyNaCl",
    "jwt": "PyJWT",
    "pytz": "pytz",
    "tzdata": "tzdata",
    "dateutil": "python-dateutil",
    "schedule": "schedule",
    "apscheduler": "APScheduler",
    "colorama": "colorama",
    "rich": "rich",
    "loguru": "loguru",
    "tqdm": "tqdm",
    "tabulate": "tabulate",
    "humanize": "humanize",
    "deep_translator": "deep-translator",
    "pyotp": "pyotp",
    "aiofiles": "aiofiles",
    "anyio": "anyio",
    "sniffio": "sniffio",
    "nest_asyncio": "nest_asyncio",
    "cachetools": "cachetools",
    "pydantic": "pydantic",
    "tenacity": "tenacity",
    "backoff": "backoff",
    "ratelimit": "ratelimit",
    "shortuuid": "shortuuid",
    "orjson": "orjson",
    "ujson": "ujson",
    "socks": "PySocks",
    "websocket": "websocket-client",
    "websockets": "websockets",
    "dns": "dnspython",
    "dnspython": "dnspython",
    "gspread": "gspread",
    "oauth2client": "oauth2client",
    "google": "google-auth",
    "stripe": "stripe",
    "fpdf": "fpdf2",
    "docx": "python-docx",
    "email_validator": "email-validator",
    "pkg_resources": "setuptools",
    "setuptools": "setuptools",
    "selenium": "selenium",
    "playwright": "playwright",
    "babel": "Babel",
    "uvloop": "uvloop",
    "gunicorn": "gunicorn",
}

HEAVY_PACKAGES_SKIP = {
    "tensorflow", "torch", "torchvision", "torchaudio", "scipy",
    "scikit-learn", "sklearn", "cv2", "opencv-python",
    "transformers", "spacy", "keras",
}

FALLBACK_STDLIB = {
    "abc", "argparse", "ast", "asyncio", "atexit", "base64", "binascii",
    "bisect", "builtins", "calendar", "cgi", "cmath", "cmd", "code", "codecs",
    "collections", "colorsys", "concurrent", "configparser", "contextlib",
    "contextvars", "copy", "csv", "ctypes", "dataclasses", "datetime",
    "decimal", "difflib", "dis", "email", "encodings", "enum", "errno",
    "faulthandler", "fcntl", "filecmp", "fnmatch", "fractions", "ftplib",
    "functools", "gc", "getopt", "getpass", "gettext", "glob", "gzip",
    "hashlib", "heapq", "hmac", "html", "http", "imaplib", "importlib",
    "inspect", "io", "ipaddress", "itertools", "json", "keyword", "linecache",
    "locale", "logging", "lzma", "marshal", "math", "mimetypes", "mmap",
    "multiprocessing", "netrc", "numbers", "operator", "os", "pathlib", "pdb",
    "pickle", "pkgutil", "platform", "plistlib", "poplib", "posix", "pprint",
    "profile", "pstats", "pty", "pwd", "queue", "quopri", "random", "re",
    "readline", "reprlib", "resource", "rlcompleter", "runpy", "sched",
    "secrets", "select", "selectors", "shelve", "shlex", "shutil", "signal",
    "site", "smtplib", "socket", "socketserver", "sqlite3", "ssl", "stat",
    "statistics", "string", "struct", "subprocess", "sys", "sysconfig",
    "tarfile", "tempfile", "termios", "textwrap", "threading", "time",
    "timeit", "tkinter", "token", "tokenize", "traceback", "tracemalloc",
    "tty", "turtle", "types", "typing", "unicodedata", "unittest", "urllib",
    "uuid", "venv", "warnings", "wave", "weakref", "webbrowser", "winreg",
    "wsgiref", "xml", "xmlrpc", "zipfile", "zipimport", "zlib", "zoneinfo",
}

NODE_BUILTINS = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console",
    "constants", "crypto", "dgram", "diagnostics_channel", "dns", "domain",
    "events", "fs", "http", "http2", "https", "inspector", "module", "net",
    "os", "path", "perf_hooks", "process", "punycode", "querystring",
    "readline", "repl", "stream", "string_decoder", "timers", "tls",
    "trace_events", "tty", "url", "util", "v8", "vm", "wasi", "worker_threads",
    "zlib", "node:fs", "node:path", "node:http", "node:https", "node:os",
    "node:crypto", "node:child_process", "node:url", "node:util", "node:events",
}

# Environment keys belonging ONLY to the hosting bot — NEVER leak to hosted child bots
HOSTING_ENV_KEYS_STRIP = (
    "BOT_TOKEN", "TOKEN", "TG_TOKEN", "TG_BOT_TOKEN", "API_TOKEN",
    "OWNER_ID", "BACKUP_CHANNEL_ID", "PORT", "HOSTING_BOT_TOKEN",
    "RENDER_EXTERNAL_URL", "RENDER_EXTERNAL_HOSTNAME", "RENDER_SERVICE_ID",
)


def get_stdlib_modules():
    if hasattr(sys, "stdlib_module_names"):
        return set(sys.stdlib_module_names) | FALLBACK_STDLIB
    return FALLBACK_STDLIB


def is_owner(user_id):
    return int(user_id) == OWNER_ID


def resolve_work_dir(stored_dir):
    if os.path.isabs(stored_dir):
        if os.path.exists(stored_dir):
            return stored_dir
        rel = os.path.basename(stored_dir)
        return os.path.join(UPLOAD_BOTS_DIR, rel)
    return os.path.join(UPLOAD_BOTS_DIR, stored_dir)


def get_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def build_isolated_child_env(work_dir):
    env = os.environ.copy()
    for k in HOSTING_ENV_KEYS_STRIP:
        env.pop(k, None)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PORT"] = str(get_free_port())
    dotenv_path = os.path.join(work_dir, ".env")
    if os.path.exists(dotenv_path):
        try:
            with open(dotenv_path, "r", encoding="utf-8", errors="ignore") as fp:
                for ln in fp:
                    s = ln.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("\"'")
                    if not k or v == TOKEN or k.upper() == "PORT":
                        continue
                    env[k] = v
        except Exception:
            pass
    return env


# --- Database Setup & Helpers ---
def init_db():
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute(
            """CREATE TABLE IF NOT EXISTS user_files (
                file_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                file_name TEXT,
                file_type TEXT,
                work_dir TEXT,
                entry_file TEXT,
                was_running INTEGER DEFAULT 0,
                UNIQUE(user_id, file_name)
            )"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS allowed_users (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER DEFAULT 0,
                added_at TEXT DEFAULT ''
            )"""
        )
        c.execute("PRAGMA table_info(user_files)")
        cols = [r[1] for r in c.fetchall()]
        if "was_running" not in cols:
            c.execute("ALTER TABLE user_files ADD COLUMN was_running INTEGER DEFAULT 0")
        conn.commit()
        conn.close()


def is_authorized(user_id):
    uid = int(user_id)
    if uid == OWNER_ID:
        return True
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        row = conn.execute("SELECT 1 FROM allowed_users WHERE user_id = ? LIMIT 1", (uid,)).fetchone()
        conn.close()
        return row is not None


def can_manage_file(user_id, file_row):
    if not file_row:
        return False
    return is_owner(user_id) or int(file_row[1]) == int(user_id)


def add_allowed_user_db(target_uid, added_by):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        conn.execute(
            "INSERT OR REPLACE INTO allowed_users (user_id, added_by, added_at) VALUES (?, ?, ?)",
            (int(target_uid), int(added_by), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
        conn.close()


def remove_allowed_user_db(target_uid):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        conn.execute("DELETE FROM allowed_users WHERE user_id = ?", (int(target_uid),))
        conn.commit()
        conn.close()


def get_allowed_users_db():
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        rows = conn.execute("SELECT user_id, added_by, added_at FROM allowed_users ORDER BY rowid DESC").fetchall()
        conn.close()
        return rows


def upsert_user_file(user_id, file_name, file_type, work_dir_rel, entry_file):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute(
            "SELECT file_id FROM user_files WHERE user_id = ? AND file_name = ?",
            (user_id, file_name),
        )
        row = c.fetchone()
        if row:
            file_id = row[0]
            c.execute(
                """UPDATE user_files
                   SET file_type = ?, work_dir = ?, entry_file = ?
                   WHERE file_id = ?""",
                (file_type, work_dir_rel, entry_file, file_id),
            )
        else:
            c.execute(
                """INSERT INTO user_files (user_id, file_name, file_type, work_dir, entry_file, was_running)
                   VALUES (?, ?, ?, ?, ?, 0)""",
                (user_id, file_name, file_type, work_dir_rel, entry_file),
            )
            file_id = c.lastrowid
        conn.commit()
        conn.close()
        return file_id


def set_was_running_db(file_id, state):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute("UPDATE user_files SET was_running = ? WHERE file_id = ?", (1 if state else 0, file_id))
        conn.commit()
        conn.close()


def get_all_files_db():
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute(
            """SELECT file_id, user_id, file_name, file_type, work_dir, entry_file, was_running
               FROM user_files ORDER BY file_id DESC"""
        )
        rows = c.fetchall()
        conn.close()
        return rows


def get_files_for_viewer_db(viewer_id):
    if is_owner(viewer_id):
        return get_all_files_db()
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        rows = conn.execute(
            """SELECT file_id, user_id, file_name, file_type, work_dir, entry_file, was_running
               FROM user_files WHERE user_id = ? ORDER BY file_id DESC""",
            (int(viewer_id),),
        ).fetchall()
        conn.close()
        return rows


def get_file_by_id_db(file_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute(
            """SELECT file_id, user_id, file_name, file_type, work_dir, entry_file, was_running
               FROM user_files WHERE file_id = ?""",
            (file_id,),
        )
        row = c.fetchone()
        conn.close()
        return row


def delete_file_db(file_id):
    with DB_LOCK:
        conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
        c = conn.cursor()
        c.execute("DELETE FROM user_files WHERE file_id = ?", (file_id,))
        conn.commit()
        conn.close()


init_db()


# --- Telegram Cloud Backup & Restore (Zero Data Loss) ---
def backup_to_telegram(reason="auto"):
    global last_backup_msg_id
    if not BACKUP_CHANNEL_ID:
        return False

    with BACKUP_LOCK:
        tmp_zip = os.path.join(DATA_DIR, "cloud_backup.zip")
        tmp_db = os.path.join(DATA_DIR, "tmp_bot_data.db")
        try:
            with DB_LOCK:
                src = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
                dst = sqlite3.connect(tmp_db)
                src.backup(dst)
                dst.close()
                src.close()

            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                if os.path.exists(tmp_db):
                    zf.write(tmp_db, os.path.join("inf", "bot_data.db"))
                for root, dirs, files in os.walk(UPLOAD_BOTS_DIR):
                    dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
                    for f in files:
                        if f == "hosted_bot.log":
                            continue
                        full_p = os.path.join(root, f)
                        rel_p = os.path.relpath(full_p, BASE_DIR)
                        zf.write(full_p, rel_p)

            total_files = len(get_all_files_db())
            caption = (
                f"☁️ <b>Auto Cloud Backup</b>\n"
                f"📌 Reason: <code>{html.escape(reason)}</code>\n"
                f"📁 Hosted Bots: <code>{total_files}</code>\n"
                f"🕒 Time: <code>{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</code>"
            )

            with open(tmp_zip, "rb") as doc:
                msg = bot.send_document(BACKUP_CHANNEL_ID, doc, caption=caption, parse_mode="HTML")

            try:
                bot.pin_chat_message(BACKUP_CHANNEL_ID, msg.message_id, disable_notification=True)
            except Exception as e:
                logger.warning(f"Pin backup message failed: {e}")

            if last_backup_msg_id and last_backup_msg_id != msg.message_id:
                try:
                    bot.delete_message(BACKUP_CHANNEL_ID, last_backup_msg_id)
                except Exception:
                    pass
            last_backup_msg_id = msg.message_id
            logger.info(f"Cloud backup uploaded ({reason}).")
            return True
        except Exception as e:
            logger.error(f"Cloud backup failed: {e}")
            return False
        finally:
            for p in (tmp_zip, tmp_db):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass


def trigger_async_backup(reason="update"):
    if BACKUP_CHANNEL_ID and not shutting_down:
        Thread(target=backup_to_telegram, args=(reason,), daemon=True).start()


def restore_from_telegram():
    global last_backup_msg_id
    if not BACKUP_CHANNEL_ID:
        return False

    if get_all_files_db() or get_allowed_users_db():
        return False

    try:
        chat = bot.get_chat(BACKUP_CHANNEL_ID)
        pinned = chat.pinned_message
        if not pinned or not pinned.document:
            logger.info("No pinned cloud backup found to restore.")
            return False

        last_backup_msg_id = pinned.message_id
        file_info = bot.get_file(pinned.document.file_id)
        data = bot.download_file(file_info.file_path)

        tmp_zip = os.path.join(DATA_DIR, "restore_backup.zip")
        with open(tmp_zip, "wb") as f:
            f.write(data)

        with zipfile.ZipFile(tmp_zip, "r") as zf:
            for member in zf.infolist():
                target = os.path.abspath(os.path.join(BASE_DIR, member.filename))
                if not target.startswith(BASE_DIR):
                    raise ValueError("Unsafe path in backup zip")
            zf.extractall(BASE_DIR)

        os.remove(tmp_zip)
        init_db()
        logger.info("Restored all hosted bots and DB from Telegram cloud backup!")
        return True
    except Exception as e:
        logger.error(f"Restore from Telegram failed: {e}")
        return False


def periodic_backup_worker():
    while not shutting_down:
        time.sleep(AUTO_BACKUP_INTERVAL)
        if shutting_down:
            break
        if get_all_files_db() or get_allowed_users_db():
            backup_to_telegram("periodic_10m")


# --- Process Management ---
def is_bot_running(file_id):
    info = bot_scripts.get(file_id)
    if not info:
        return False
    proc = info.get("process")
    if not proc:
        return False
    try:
        ps = psutil.Process(proc.pid)
        running = ps.is_running() and ps.status() != psutil.STATUS_ZOMBIE
        if not running:
            cleanup_script_entry(file_id)
        return running
    except psutil.NoSuchProcess:
        cleanup_script_entry(file_id)
        return False
    except Exception:
        return False


def cleanup_script_entry(file_id):
    info = bot_scripts.pop(file_id, None)
    if info and info.get("log_file"):
        try:
            if not info["log_file"].closed:
                info["log_file"].close()
        except Exception:
            pass


def stop_bot_process(file_id, mark_stopped_in_db=True):
    if mark_stopped_in_db:
        set_was_running_db(file_id, False)
    info = bot_scripts.get(file_id)
    if not info:
        return
    try:
        proc = info.get("process")
        if proc and proc.pid:
            try:
                parent = psutil.Process(proc.pid)
                for child in parent.children(recursive=True):
                    try:
                        child.terminate()
                    except Exception:
                        pass
                parent.terminate()
                try:
                    parent.wait(timeout=4)
                except psutil.TimeoutExpired:
                    for child in parent.children(recursive=True):
                        try:
                            child.kill()
                        except Exception:
                            pass
                    parent.kill()
            except psutil.NoSuchProcess:
                pass
    except Exception as e:
        logger.error(f"Error stopping process {file_id}: {e}")
    finally:
        cleanup_script_entry(file_id)


# --- Safe Messaging Helpers ---
def safe_send(chat_id, text, reply_markup=None):
    try:
        return bot.send_message(chat_id, text, reply_markup=reply_markup, parse_mode="HTML")
    except Exception as e:
        logger.warning(f"HTML send failed: {e}")
        plain = re.sub(r"<[^>]+>", "", text)
        return bot.send_message(chat_id, plain, reply_markup=reply_markup, parse_mode=None)


def safe_edit(chat_id, message_id, text, reply_markup=None):
    try:
        return bot.edit_message_text(
            text, chat_id, message_id, reply_markup=reply_markup, parse_mode="HTML"
        )
    except Exception as e:
        logger.warning(f"HTML edit failed: {e}")
        try:
            plain = re.sub(r"<[^>]+>", "", text)
            return bot.edit_message_text(
                plain, chat_id, message_id, reply_markup=reply_markup, parse_mode=None
            )
        except Exception:
            return safe_send(chat_id, text, reply_markup=reply_markup)


# --- Menu Builders ---
def get_main_menu_markup(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        types.KeyboardButton("🚀 Upload File"),
        types.KeyboardButton("📁 Check Files"),
    )
    if is_owner(user_id):
        markup.add(types.KeyboardButton("👥 Manage Access"))
    return markup


def send_main_menu(chat_id, user_id=None, custom_header=None):
    uid = user_id or chat_id
    files = get_files_for_viewer_db(uid)
    running_count = sum(1 for row in files if is_bot_running(row[0]))
    cloud_status = "🟢 Active" if BACKUP_CHANNEL_ID else "⚪ Not Set"

    role_line = "👑 <b>Owner Personal Hosting Bot</b>" if is_owner(uid) else "🤖 <b>Authorized Hosting Panel</b>"
    header = custom_header or role_line
    access_line = f"\n👥 <b>Access Users:</b> <code>{len(get_allowed_users_db())}</code>" if is_owner(uid) else ""
    text = (
        f"{header}\n\n"
        f"📁 <b>Hosted Files:</b> <code>{len(files)}</code> | 🟢 <b>Running:</b> <code>{running_count}</code>{access_line}\n"
        f"☁️ <b>Cloud Auto-Backup:</b> {cloud_status}\n\n"
        f"💡 যেকোনো <code>.py</code>, <code>.js</code> বা <code>.zip</code> ফাইল পাঠালেই আলাদা আইসোলেটেড পরিবেশে অটো হোস্টিং শুরু হবে!"
    )
    safe_send(chat_id, text, reply_markup=get_main_menu_markup(uid))


def build_check_files_markup(viewer_id):
    files = get_files_for_viewer_db(viewer_id)
    if not files:
        return None, "📂 <b>কোনো ফাইল আপলোড করা নেই।</b>\n\nযেকোনো <code>.py</code>, <code>.js</code> বা <code>.zip</code> ফাইল এখানে পাঠান।"

    markup = types.InlineKeyboardMarkup(row_width=1)
    for file_id, file_owner_id, file_name, file_type, _, _, _ in files:
        running = is_bot_running(file_id)
        icon = "🟢 Running" if running else "🔴 Stopped"
        owner_tag = f" [U:{file_owner_id}]" if (is_owner(viewer_id) and int(file_owner_id) != OWNER_ID) else ""
        display_name = file_name if len(file_name) <= 24 else file_name[:21] + "..."
        btn_text = f"📄 {display_name} ({file_type.upper()}){owner_tag} - {icon}"
        markup.add(types.InlineKeyboardButton(btn_text, callback_data=f"finfo:{file_id}"))

    return markup, "📁 <b>আপনার হোস্ট করা ফাইলসমূহ:</b>\nনিচ থেকে একটি ফাইল সিলেক্ট করুন:"


def build_file_control_markup(file_id):
    running = is_bot_running(file_id)
    markup = types.InlineKeyboardMarkup(row_width=2)
    btn_toggle = types.InlineKeyboardButton("🛑 Stop", callback_data=f"fstop:{file_id}") if running else types.InlineKeyboardButton("▶️ Start", callback_data=f"fstart:{file_id}")
    btn_restart = types.InlineKeyboardButton("🔄 Full Restart", callback_data=f"frst_warn:{file_id}")
    btn_logs = types.InlineKeyboardButton("📜 View Logs", callback_data=f"flogs:{file_id}")
    btn_delete = types.InlineKeyboardButton("🗑️ Delete File", callback_data=f"fdel:{file_id}")
    btn_back = types.InlineKeyboardButton("🔙 Back", callback_data="flist")

    markup.add(btn_toggle, btn_restart)
    markup.add(btn_logs, btn_delete)
    markup.add(btn_back)
    return markup


def build_access_mgmt_ui():
    users = get_allowed_users_db()
    lines = [
        f"🔐 <b>ADMIN ACCESS CONTROL PANEL</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"👑 <b>Owner ID:</b> <code>{OWNER_ID}</code>\n"
        f"👥 <b>Access List ({len(users)} Users):</b>\n"
    ]
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(types.InlineKeyboardButton("➕ Add Access (User ID)", callback_data="acc_add"))
    if not users:
        lines.append("<i>এখনও অন্য কোনো ইউজারকে অ্যাক্সেস দেওয়া হয়নি।</i>")
    else:
        for idx, (uid, _, added_at) in enumerate(users, start=1):
            lines.append(f"{idx}. <code>{uid}</code> · <i>{html.escape(added_at or '-')}</i>")
            markup.add(types.InlineKeyboardButton(f"🗑️ Remove Access: {uid}", callback_data=f"acc_del:{uid}"))
    markup.add(types.InlineKeyboardButton("🔄 Refresh List", callback_data="acc_home"))
    return "\n".join(lines), markup


def read_hosted_bot_logs(file_row, max_chars=3000):
    work_dir = resolve_work_dir(file_row[4])
    log_path = os.path.join(work_dir, "hosted_bot.log")
    if not os.path.exists(log_path):
        return None, "<i>এখনও কোনো লগ তৈরি হয়নি। বটটি একবার Start করুন।</i>"
    try:
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        if not content.strip():
            return log_path, "<i>লগ ফাইল বর্তমানে খালি।</i>"
        tail = content[-max_chars:]
        if len(content) > max_chars:
            tail = "...(আগের অংশ বাদ দেওয়া হয়েছে)\n" + tail
        return log_path, f"<pre>{html.escape(tail)}</pre>"
    except Exception as e:
        return None, f"<i>লগ পড়া যায়নি: {html.escape(str(e))}</i>"


# --- Syntax / Indentation Checker & Auto-Fixer ---
def attempt_syntax_fix(code, err):
    lineno = err.lineno or 1
    msg = (err.msg or "").lower()

    expanded = code.expandtabs(4)
    try:
        ast.parse(expanded)
        return expanded, "Tab এবং Space এর মিশ্রণ ঠিক করে 4-Space Indentation করা হয়েছে।"
    except SyntaxError:
        pass

    work_lines = expanded.splitlines(keepends=True)
    idx = max(0, min(lineno - 1, len(work_lines) - 1))

    if "expected ':'" in msg or "invalid syntax" in msg:
        target = work_lines[idx].rstrip("\r\n")
        stripped = target.strip()
        if re.match(r"^(def|class|if|elif|else|for|while|try|except|finally|with|async\s+def|async\s+for|async\s+with)\b", stripped) and not stripped.endswith(":"):
            test_lines = list(work_lines)
            ending = "\n" if work_lines[idx].endswith("\n") else ""
            test_lines[idx] = target + ":" + ending
            candidate = "".join(test_lines)
            try:
                ast.parse(candidate)
                return candidate, f"লাইন {lineno}-এর শেষে মিসিং কোলন (:) যোগ করা হয়েছে।"
            except SyntaxError:
                pass

    if "expected an indented block" in msg:
        prev_indent = 0
        for j in range(idx - 1, -1, -1):
            if work_lines[j].strip():
                prev_indent = len(work_lines[j]) - len(work_lines[j].lstrip(" "))
                break
        test_lines = list(work_lines)
        test_lines[idx] = (" " * (prev_indent + 4)) + test_lines[idx].lstrip(" ")
        candidate = "".join(test_lines)
        try:
            ast.parse(candidate)
            return candidate, f"লাইন {lineno}-এ সঠিক Indentation (4 space) বসানো হয়েছে।"
        except SyntaxError:
            pass

    if "unexpected indent" in msg or "unindent does not match" in msg:
        valid_indents = set()
        for j in range(idx - 1, -1, -1):
            s = work_lines[j].strip()
            if s and not s.startswith("#"):
                valid_indents.add(len(work_lines[j]) - len(work_lines[j].lstrip(" ")))
        cur_indent = len(work_lines[idx]) - len(work_lines[idx].lstrip(" "))
        for target_ind in sorted(valid_indents, key=lambda x: abs(x - cur_indent)):
            test_lines = list(work_lines)
            test_lines[idx] = (" " * target_ind) + test_lines[idx].lstrip(" ")
            candidate = "".join(test_lines)
            try:
                ast.parse(candidate)
                return candidate, f"লাইন {lineno}-এর ভুল Indentation ঠিক করে {target_ind} space করা হয়েছে।"
            except SyntaxError:
                continue

    return None, None


def format_syntax_error_report(code, err, file_name):
    lines = code.splitlines()
    lineno = err.lineno or 1
    start = max(0, lineno - 3)
    end = min(len(lines), lineno + 2)

    snippet_lines = []
    for i in range(start, end):
        prefix = "👉" if (i + 1) == lineno else "  "
        snippet_lines.append(f"{prefix} {i + 1}: {lines[i]}")
    snippet = "\n".join(snippet_lines)

    fixed_code, fix_note = attempt_syntax_fix(code, err)

    report = (
        f"⚠️ <b>কোডে Syntax / Indentation Error পাওয়া গেছে!</b>\n\n"
        f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
        f"📍 <b>Line:</b> <code>{lineno}</code>\n"
        f"❌ <b>Error:</b> <code>{html.escape(str(err.msg))}</code>\n\n"
        f"<b>সমস্যার অংশ:</b>\n<pre>{html.escape(snippet)}</pre>"
    )

    if fixed_code:
        fixed_lines = fixed_code.splitlines()
        fixed_snippet_lines = [
            f"   {i + 1}: {fixed_lines[i]}"
            for i in range(start, min(len(fixed_lines), end))
        ]
        fixed_snippet = "\n".join(fixed_snippet_lines)
        report += (
            f"\n✅ <b>সমাধান ({html.escape(fix_note)}):</b>\n"
            f"<pre>{html.escape(fixed_snippet)}</pre>\n"
            f"👇 নিচের বাটনে চাপ দিলে অটো ফিক্স হয়ে বট চালু হয়ে যাবে!"
        )
    else:
        report += (
            f"\n💡 <b>কিভাবে ঠিক করবেন:</b>\n"
            f"লাইন <code>{lineno}</code>-এর আগে অতিরিক্ত বা কম Space/Tab, ব্র্যাকেট <code>()</code> বা কোলন <code>:</code> চেক করে ফাইলটি পুনরায় পাঠান।"
        )
    return report, fixed_code


# --- Bot Token Inspector & Auto-Replacer ---
TOKEN_REGEX = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,60}\b")


def is_telegram_bot_code(code):
    indicators = [
        "telebot", "aiogram", "pyrogram", "telethon", "telegram",
        "BOT_TOKEN", "API_TOKEN", "TOKEN", "TeleBot(", "ApplicationBuilder",
        "Application.builder"
    ]
    lower_code = code.lower()
    return any(ind.lower() in lower_code for ind in indicators)


def has_valid_distinct_token(code, work_dir=None):
    for tok in TOKEN_REGEX.findall(code):
        if tok == TOKEN:
            return "same_as_host"
        if not tok.startswith("123456") and "your" not in tok.lower() and "example" not in tok.lower():
            return "valid"
    if work_dir:
        dotenv_p = os.path.join(work_dir, ".env")
        if os.path.exists(dotenv_p):
            try:
                with open(dotenv_p, "r", encoding="utf-8", errors="ignore") as fp:
                    for tok in TOKEN_REGEX.findall(fp.read()):
                        if tok != TOKEN and not tok.startswith("123456"):
                            return "valid"
            except Exception:
                pass
    return "missing"


def needs_bot_token(code, work_dir=None):
    if not is_telegram_bot_code(code):
        return False
    status = has_valid_distinct_token(code, work_dir=work_dir)
    if status == "same_as_host":
        return "same_as_host"
    if status == "valid":
        return False

    placeholder_or_env_patterns = [
        r"(?im)^\s*(?:BOT_?|API_?|TG_?)?TOKEN\s*=\s*['\"]\s*['\"]",
        r"(?im)^\s*(?:BOT_?|API_?|TG_?)?TOKEN\s*=\s*['\"][^'\"]*(?:your|token|here|enter|put|replace|xxx|12345)[^'\"]*['\"]",
        r"(?im)^\s*(?:BOT_?|API_?|TG_?)?TOKEN\s*=\s*(?:os\.getenv|os\.environ\.get|os\.environ\[)",
        r"(?i)TeleBot\(\s*['\"](?:\s*|[^'\"]*(?:your|token|here|xxx|12345)[^'\"]*)['\"]",
        r"(?i)TeleBot\(\s*(?:os\.getenv|os\.environ)",
        r"(?i)\bBot\(\s*(?:token\s*=\s*)?['\"](?:\s*|[^'\"]*(?:your|token|here|xxx|12345)[^'\"]*)['\"]",
        r"(?i)\.token\(\s*(?:['\"](?:\s*|[^'\"]*(?:your|token|here|xxx|12345)[^'\"]*)['\"]|os\.getenv|os\.environ)",
    ]
    return any(re.search(pat, code) for pat in placeholder_or_env_patterns)


def replace_or_inject_token(code, new_token):
    new_token = new_token.strip()
    updated = code

    if TOKEN_REGEX.search(updated):
        return TOKEN_REGEX.sub(new_token, updated)

    env_pat = re.compile(
        r"(?im)^(\s*(?:BOT_?|API_?|TG_?)?TOKEN\s*=\s*)(?:os\.getenv\([^\n]+\)|os\.environ\.get\([^\n]+\)|os\.environ\[[^\n]+\])(?:\.strip\(\))?"
    )
    if env_pat.search(updated):
        return env_pat.sub(lambda m: f'{m.group(1)}"{new_token}"', updated, count=1)

    assign_pat = re.compile(
        r"(?im)^(\s*(?:const|let|var\s+)?(?:BOT_?|API_?|TG_?)?TOKEN\s*=\s*)(['\"])(.*?)(\2)"
    )
    if assign_pat.search(updated):
        return assign_pat.sub(lambda m: f"{m.group(1)}{m.group(2)}{new_token}{m.group(2)}", updated, count=1)

    ctor_patterns = [
        r"(TeleBot\(\s*)(['\"])(.*?)(\2)",
        r"(\bBot\(\s*(?:token\s*=\s*)?)(['\"])(.*?)(\2)",
        r"(\.token\(\s*)(['\"])(.*?)(\2)",
        r"(bot_token\s*=\s*)(['\"])(.*?)(\2)",
        r"(new\s+(?:TelegramBot|Telegraf)\(\s*)(['\"])(.*?)(\2)",
    ]
    for pat in ctor_patterns:
        cpat = re.compile(pat)
        if cpat.search(updated):
            return cpat.sub(lambda m: f"{m.group(1)}{m.group(2)}{new_token}{m.group(2)}", updated, count=1)

    return f'BOT_TOKEN = "{new_token}"\nTOKEN = "{new_token}"\n' + updated


# --- Module Detection & Installation ---
def extract_python_imports(work_dir):
    imports = set()
    local_modules = set()

    for root, dirs, files in os.walk(work_dir):
        for d in dirs:
            local_modules.add(d)
        for f in files:
            if f.endswith(".py"):
                local_modules.add(os.path.splitext(f)[0])
                fpath = os.path.join(root, f)
                src = ""
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                        src = fp.read()
                    tree = ast.parse(src)
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Import):
                            for alias in node.names:
                                imports.add(alias.name.split(".")[0])
                        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                            imports.add(node.module.split(".")[0])
                except Exception:
                    for line in src.splitlines():
                        m = re.match(r"^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
                        if m:
                            imports.add(m.group(1))

    stdlib = get_stdlib_modules()
    return {m for m in imports if m not in stdlib and m not in local_modules and not m.startswith("_")}


def is_module_installed(mod_name):
    try:
        return importlib.util.find_spec(mod_name) is not None
    except Exception:
        return False


def get_missing_python_packages(work_dir):
    missing_pkgs = []
    seen = set()

    req_path = os.path.join(work_dir, "requirements.txt")
    if os.path.exists(req_path):
        try:
            with open(req_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    pkg_base = re.split(r"[=<>!~;\[]", line)[0].strip()
                    if pkg_base.lower() in HEAVY_PACKAGES_SKIP:
                        continue
                    if line not in seen:
                        seen.add(line)
                        missing_pkgs.append(line)
        except Exception:
            pass

    for mod in sorted(extract_python_imports(work_dir)):
        if is_module_installed(mod):
            continue
        pkg = PACKAGE_MAP.get(mod.lower(), mod)
        if pkg.lower() in HEAVY_PACKAGES_SKIP or mod.lower() in HEAVY_PACKAGES_SKIP:
            continue
        if pkg not in seen:
            seen.add(pkg)
            missing_pkgs.append(pkg)

    return missing_pkgs


def extract_js_packages(work_dir):
    pkgs = set()
    for root, _, files in os.walk(work_dir):
        if "node_modules" in root:
            continue
        for f in files:
            if f.endswith(".js"):
                fpath = os.path.join(root, f)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as fp:
                        src = fp.read()
                    for m in re.findall(r"require\(\s*['\"]([^'\"]+)['\"]\s*\)", src):
                        if not m.startswith(".") and not m.startswith("/") and m not in NODE_BUILTINS:
                            pkgs.add(m.split("/")[0] if not m.startswith("@") else "/".join(m.split("/")[:2]))
                    for m in re.findall(r"import\s+.*?\s+from\s+['\"]([^'\"]+)['\"]", src):
                        if not m.startswith(".") and not m.startswith("/") and m not in NODE_BUILTINS:
                            pkgs.add(m.split("/")[0] if not m.startswith("@") else "/".join(m.split("/")[:2]))
                except Exception:
                    pass
    return sorted(pkgs)


def _run_pip_install(args):
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", "--quiet"] + args
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 and "externally-managed-environment" in (res.stderr or "").lower():
        cmd.insert(5, "--break-system-packages")
        res = subprocess.run(cmd, capture_output=True, text=True)
    return res


def install_python_packages(packages, chat_id=None, status_msg_id=None):
    if not packages:
        return True, ""

    pkg_list_text = "\n".join(f"• <code>{html.escape(p)}</code>" for p in packages)
    if chat_id and status_msg_id:
        safe_edit(
            chat_id,
            status_msg_id,
            f"📦 <b>প্রয়োজনীয় মডিউলগুলো ইনস্টল হচ্ছে...</b>\n\n{pkg_list_text}\n\n⏳ অনুগ্রহ করে অপেক্ষা করুন...",
        )

    res = _run_pip_install(packages)
    if res.returncode == 0:
        if chat_id and status_msg_id:
            safe_edit(
                chat_id,
                status_msg_id,
                f"✅ <b>সব মডিউল সফলভাবে ইনস্টল সম্পন্ন হয়েছে!</b>\n\n{pkg_list_text}",
            )
        return True, ""

    failed = []
    for pkg in packages:
        r = _run_pip_install([pkg])
        if r.returncode != 0:
            failed.append(pkg)

    if not failed:
        return True, ""
    return False, f"ইনস্টল করা যায়নি: {', '.join(failed)}"


def install_js_packages(packages, work_dir, chat_id=None, status_msg_id=None):
    if not packages:
        return True, ""
    missing = [p for p in packages if not os.path.exists(os.path.join(work_dir, "node_modules", p))]
    if not missing:
        return True, ""

    if chat_id and status_msg_id:
        pkg_list_text = "\n".join(f"• <code>{html.escape(p)}</code>" for p in missing)
        safe_edit(chat_id, status_msg_id, f"📦 <b>Node.js মডিউল ইনস্টল হচ্ছে...</b>\n\n{pkg_list_text}\n\n⏳ অপেক্ষা করুন...")
    try:
        res = subprocess.run(
            ["npm", "install", "--no-audit", "--no-fund"] + missing,
            cwd=work_dir,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return True, ""
        return False, res.stderr[:400]
    except FileNotFoundError:
        return False, "এই সার্ভারে Node.js (npm) ইনস্টল করা নেই।"


def find_entry_file(work_dir):
    preferred = ["main.py", "bot.py", "app.py", "run.py", "start.py", "index.js", "bot.js", "app.js"]
    for name in preferred:
        if os.path.exists(os.path.join(work_dir, name)):
            return name
    for f in sorted(os.listdir(work_dir)):
        if f.endswith(".py") or f.endswith(".js"):
            return f
    for root, _, files in os.walk(work_dir):
        for name in preferred:
            if name in files:
                return os.path.relpath(os.path.join(root, name), work_dir)
        for f in sorted(files):
            if f.endswith(".py") or f.endswith(".js"):
                return os.path.relpath(os.path.join(root, f), work_dir)
    return None


# --- Script Runner & Runtime Monitor ---
def launch_and_monitor(file_id, chat_id, status_msg_id=None, retry_count=0, silent_auto_resume=False):
    row = get_file_by_id_db(file_id)
    if not row:
        if status_msg_id:
            safe_edit(chat_id, status_msg_id, "❌ ফাইলটি ডাটাবেসে পাওয়া যায়নি।")
        return

    _, file_owner_id, file_name, file_type, work_dir_stored, entry_file, _ = row
    work_dir = resolve_work_dir(work_dir_stored)
    entry_path = os.path.join(work_dir, entry_file)

    if not os.path.exists(entry_path):
        if status_msg_id:
            safe_edit(chat_id, status_msg_id, f"❌ ফাইল <code>{html.escape(file_name)}</code> পাওয়া যায়নি।")
        return

    if entry_file.endswith(".py"):
        with open(entry_path, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()

        try:
            ast.parse(code)
        except SyntaxError as err:
            report, fixed_code = format_syntax_error_report(code, err, file_name)
            markup = None
            if fixed_code:
                with STATE_LOCK:
                    pending_fixes[file_id] = fixed_code
                markup = types.InlineKeyboardMarkup()
                markup.add(types.InlineKeyboardButton("🔧 Auto-Fix & Start", callback_data=f"autofix:{file_id}"))
            if status_msg_id:
                safe_edit(chat_id, status_msg_id, report, reply_markup=markup)
            else:
                safe_send(chat_id, report, reply_markup=markup)
            return

        tok_status = needs_bot_token(code, work_dir=work_dir)
        if tok_status:
            with STATE_LOCK:
                user_states[int(chat_id)] = {"action": "await_token", "file_id": file_id}
            if tok_status == "same_as_host":
                msg_txt = (
                    f"⚠️ <b>এই ফাইলে আপনার Hosting Bot-এর নিজের টোকেন দেওয়া আছে!</b>\n\n"
                    f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
                    f"একই টোকেন দিয়ে ২টি বট চালালে আপনার হোস্টিং বটটি বন্ধ হয়ে যাবে।\n\n"
                    f"👉 অনুগ্রহ করে হোস্ট করার জন্য <b>অন্য একটি নতুন Bot Token</b> মেসেজে পাঠান:"
                )
            else:
                msg_txt = (
                    f"🔑 <b>Bot Token প্রয়োজন!</b>\n\n"
                    f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
                    f"আপনার কোডে সরাসরি Bot Token দেওয়া নেই অথবা <code>os.getenv</code> ব্যবহার করা হয়েছে।\n\n"
                    f"👉 অনুগ্রহ করে আপনার সঠিক <b>Bot Token</b> টি মেসেজে পাঠান (আমি অটোমেটিক ফাইলে বসিয়ে বট চালু করে দেবো):"
                )
            if status_msg_id:
                safe_edit(chat_id, status_msg_id, msg_txt)
            else:
                safe_send(chat_id, msg_txt)
            return

        missing_pkgs = get_missing_python_packages(work_dir)
        if missing_pkgs:
            ok, err_txt = install_python_packages(missing_pkgs, chat_id, status_msg_id)
            if not ok and chat_id:
                safe_send(chat_id, f"⚠️ কিছু মডিউল ইনস্টল হয়নি: <code>{html.escape(err_txt)}</code>")

    elif entry_file.endswith(".js"):
        if not shutil.which("node"):
            err_msg = "⚠️ এই সার্ভারে Node.js ইনস্টল নেই, তাই এখানে শুধু <code>.py</code> বট চালানো যাবে।"
            if status_msg_id:
                safe_edit(chat_id, status_msg_id, err_msg)
            return
        js_pkgs = extract_js_packages(work_dir)
        if js_pkgs:
            install_js_packages(js_pkgs, work_dir, chat_id, status_msg_id)

    stop_bot_process(file_id, mark_stopped_in_db=False)

    log_path = os.path.join(work_dir, "hosted_bot.log")
    try:
        log_file = open(log_path, "w", encoding="utf-8", errors="ignore")
        env = build_isolated_child_env(work_dir)

        cmd = ["node", entry_path] if entry_file.endswith(".js") else [sys.executable, entry_path]
        proc = subprocess.Popen(
            cmd,
            cwd=work_dir,
            stdout=log_file,
            stderr=log_file,
            stdin=subprocess.PIPE,
            env=env,
        )

        bot_scripts[file_id] = {
            "process": proc,
            "log_file": log_file,
            "file_name": file_name,
            "user_id": file_owner_id,
            "work_dir": work_dir,
            "entry_file": entry_file,
            "start_time": datetime.now(),
        }
        set_was_running_db(file_id, True)

        if status_msg_id:
            safe_edit(
                chat_id,
                status_msg_id,
                f"🚀 <b>বট চালু করা হচ্ছে...</b>\n📄 File: <code>{html.escape(file_name)}</code>\n⏳ স্ট্যাটাস চেক করা হচ্ছে...",
            )

        Thread(
            target=monitor_launched_bot,
            args=(file_id, proc, log_path, chat_id, status_msg_id, retry_count, silent_auto_resume),
            daemon=True,
        ).start()

    except Exception as e:
        set_was_running_db(file_id, False)
        if status_msg_id:
            safe_edit(chat_id, status_msg_id, f"❌ বট রান করতে সমস্যা হয়েছে:\n<code>{html.escape(str(e))}</code>")


def monitor_launched_bot(file_id, proc, log_path, chat_id, status_msg_id, retry_count, silent_auto_resume):
    time.sleep(4.0)
    row = get_file_by_id_db(file_id)
    if not row:
        return
    _, _, file_name, _, work_dir_stored, entry_file, _ = row
    work_dir = resolve_work_dir(work_dir_stored)
    entry_path = os.path.join(work_dir, entry_file)

    if proc.poll() is None:
        trigger_async_backup(f"started:{file_name}")
        if not silent_auto_resume:
            ok_txt = (
                f"✅ <b>বট সফলভাবে চালু হয়েছে!</b>\n\n"
                f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
                f"🆔 <b>PID:</b> <code>{proc.pid}</code>\n"
                f"🟢 <b>Status:</b> Running 24/7"
            )
            if status_msg_id:
                safe_edit(chat_id, status_msg_id, ok_txt)
            else:
                safe_send(chat_id, ok_txt)
            send_main_menu(chat_id, user_id=chat_id, custom_header="🏠 <b>Main Menu (/start)</b>")
        return

    cleanup_script_entry(file_id)
    set_was_running_db(file_id, False)
    logs = ""
    try:
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            logs = f.read()
    except Exception:
        pass

    m_py = re.search(r"(?:ModuleNotFoundError|ImportError):\s*No module named ['\"]([^'\"]+)['\"]", logs)
    m_js = re.search(r"Cannot find module ['\"]([^'\"]+)['\"]", logs)
    if (m_py or m_js) and retry_count < 5:
        mod_raw = (m_py.group(1) if m_py else m_js.group(1)).split(".")[0].strip()
        if m_py:
            pkg = PACKAGE_MAP.get(mod_raw.lower(), mod_raw)
            install_python_packages([pkg], chat_id, status_msg_id)
        else:
            install_js_packages([mod_raw], work_dir, chat_id, status_msg_id)
        launch_and_monitor(file_id, chat_id, status_msg_id, retry_count=retry_count + 1, silent_auto_resume=silent_auto_resume)
        return

    token_error_hints = [
        "401", "unauthorized", "invalid token", "token is invalid",
        "tokenvalidationerror", "improper token", "accesstokeninvalid"
    ]
    if any(hint in logs.lower() for hint in token_error_hints):
        with STATE_LOCK:
            user_states[int(chat_id)] = {"action": "await_token", "file_id": file_id}
        tok_txt = (
            f"❌ <b>আপনার ফাইলের Bot Token টি ভুল (Invalid/Unauthorized)!</b>\n\n"
            f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
            f"👉 অনুগ্রহ করে সঠিক <b>Bot Token</b> টি মেসেজে পাঠান (আমি অটোমেটিক ফাইলে পরিবর্তন করে রান করে দেবো):"
        )
        if status_msg_id:
            safe_edit(chat_id, status_msg_id, tok_txt)
        else:
            safe_send(chat_id, tok_txt)
        return

    if ("IndentationError" in logs or "SyntaxError" in logs or "TabError" in logs) and entry_file.endswith(".py"):
        try:
            with open(entry_path, "r", encoding="utf-8", errors="ignore") as f:
                code = f.read()
            ast.parse(code)
        except SyntaxError as err:
            report, fixed_code = format_syntax_error_report(code, err, file_name)
            markup = None
            if fixed_code:
                with STATE_LOCK:
                    pending_fixes[file_id] = fixed_code
                markup = types.InlineKeyboardMarkup()
                markup.add(types.InlineKeyboardButton("🔧 Auto-Fix & Start", callback_data=f"autofix:{file_id}"))
            if status_msg_id:
                safe_edit(chat_id, status_msg_id, report, reply_markup=markup)
            else:
                safe_send(chat_id, report, reply_markup=markup)
            return

    tail_log = logs[-1500:] if logs else "No error output recorded."
    err_msg = (
        f"❌ <b>বটটি চালু হয়েই বন্ধ হয়ে গেছে!</b>\n\n"
        f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
        f"📜 <b>Error Log:</b>\n<pre>{html.escape(tail_log)}</pre>"
    )
    if status_msg_id:
        safe_edit(chat_id, status_msg_id, err_msg)
    else:
        safe_send(chat_id, err_msg)


# --- Full Restart (Data Reset) Logic ---
def perform_full_restart_with_reset(file_id, chat_id, status_msg_id):
    row = get_file_by_id_db(file_id)
    if not row:
        safe_edit(chat_id, status_msg_id, "❌ ফাইল পাওয়া যায়নি।")
        return

    _, _, file_name, file_type, work_dir_stored, entry_file, _ = row
    work_dir = resolve_work_dir(work_dir_stored)
    stop_bot_process(file_id, mark_stopped_in_db=True)

    backup_zip = os.path.join(BACKUPS_DIR, f"{file_id}_orig.zip")
    backup_single = os.path.join(BACKUPS_DIR, f"{file_id}_orig_{os.path.basename(entry_file)}")

    try:
        if file_type == "zip" and os.path.exists(backup_zip):
            if os.path.exists(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
            os.makedirs(work_dir, exist_ok=True)
            with zipfile.ZipFile(backup_zip, "r") as zf:
                zf.extractall(work_dir)
        else:
            keep_path = os.path.abspath(os.path.join(work_dir, entry_file))
            kept_content = None
            if os.path.exists(keep_path):
                with open(keep_path, "rb") as f:
                    kept_content = f.read()
            elif os.path.exists(backup_single):
                with open(backup_single, "rb") as f:
                    kept_content = f.read()

            if os.path.exists(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
            os.makedirs(work_dir, exist_ok=True)

            if kept_content is not None:
                os.makedirs(os.path.dirname(keep_path), exist_ok=True)
                with open(keep_path, "wb") as f:
                    f.write(kept_content)

        safe_edit(
            chat_id,
            status_msg_id,
            f"🧹 <b>পুরোনো সব ডাটা মুছে ফেলা হয়েছে!</b>\n🔄 <code>{html.escape(file_name)}</code> একদম নতুনভাবে রিস্টার্ট হচ্ছে...",
        )
        time.sleep(0.8)
        launch_and_monitor(file_id, chat_id, status_msg_id)
    except Exception as e:
        safe_edit(chat_id, status_msg_id, f"❌ Full Restart ব্যর্থ হয়েছে:\n<code>{html.escape(str(e))}</code>")


def safe_extract_zip(zip_path, dest_dir):
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target_path = os.path.abspath(os.path.join(dest_dir, member.filename))
            if not target_path.startswith(os.path.abspath(dest_dir)):
                raise ValueError("Unsafe zip path detected")
        zf.extractall(dest_dir)


# --- Message Handlers (Owner + Authorized Users) ---
@bot.message_handler(commands=["start"])
def handle_start(message):
    user_id = message.from_user.id
    with STATE_LOCK:
        user_states.pop(user_id, None)

    if not is_authorized(user_id):
        safe_send(
            message.chat.id,
            f"🔒 <b>Access Denied!</b>\nএই বটটি ব্যবহার করতে Bot Owner-এর কাছ থেকে Access নিন।\n🆔 আপনার ID: <code>{user_id}</code>",
        )
        return

    send_main_menu(message.chat.id, user_id=user_id)


@bot.message_handler(commands=["admin", "access"])
def handle_admin_access_cmd(message):
    user_id = message.from_user.id
    if not is_owner(user_id):
        safe_send(message.chat.id, "🔒 শুধুমাত্র Bot Owner এটি ব্যবহার করতে পারবেন।")
        return
    with STATE_LOCK:
        user_states.pop(user_id, None)
    txt, mk = build_access_mgmt_ui()
    safe_send(message.chat.id, txt, reply_markup=mk)


@bot.message_handler(commands=["backup"])
def handle_manual_backup(message):
    if not is_owner(message.from_user.id):
        return
    if not BACKUP_CHANNEL_ID:
        safe_send(message.chat.id, "⚠️ <code>BACKUP_CHANNEL_ID</code> সেট করা নেই!")
        return
    msg = safe_send(message.chat.id, "☁️ <b>ক্লাউড ব্যাকআপ নেওয়া হচ্ছে...</b>")
    ok = backup_to_telegram("manual")
    if ok:
        safe_edit(message.chat.id, msg.message_id, "✅ <b>সকল বট ও ডাটা নিরাপদে ক্লাউড চ্যানেলে ব্যাকআপ হয়েছে!</b>")
    else:
        safe_edit(message.chat.id, msg.message_id, "❌ ব্যাকআপ ব্যর্থ হয়েছে! বট চ্যানেলে Admin আছে কিনা চেক করুন।")


@bot.message_handler(content_types=["document"])
def handle_document(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    with STATE_LOCK:
        user_states.pop(user_id, None)

    if not is_authorized(user_id):
        safe_send(chat_id, "🔒 <b>Access Denied!</b>")
        return

    doc = message.document
    file_name = doc.file_name or "bot.py"
    ext = os.path.splitext(file_name)[1].lower()

    if ext not in (".py", ".js", ".zip"):
        safe_send(chat_id, "⚠️ শুধু <code>.py</code>, <code>.js</code> এবং <code>.zip</code> ফাইল সাপোর্ট করে!")
        return

    status_msg = safe_send(chat_id, f"⏳ <b><code>{html.escape(file_name)}</code> ডাউনলোড হচ্ছে...</b>")

    try:
        tg_file = bot.get_file(doc.file_id)
        content = bot.download_file(tg_file.file_path)

        safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(file_name)[0])[:30] or "bot"
        work_dir_rel = f"{user_id}_{safe_stem}_{ext.lstrip('.')}"
        work_dir = resolve_work_dir(work_dir_rel)

        # Only stop this SAME user's previous bot with the same file name
        for row in get_all_files_db():
            if int(row[1]) == int(user_id) and row[2] == file_name:
                stop_bot_process(row[0], mark_stopped_in_db=True)

        if os.path.exists(work_dir):
            shutil.rmtree(work_dir, ignore_errors=True)
        os.makedirs(work_dir, exist_ok=True)

        file_type = ext.lstrip(".")
        if ext == ".zip":
            zip_tmp = os.path.join(work_dir, file_name)
            with open(zip_tmp, "wb") as f:
                f.write(content)
            safe_extract_zip(zip_tmp, work_dir)
            os.remove(zip_tmp)

            entry_file = find_entry_file(work_dir)
            if not entry_file:
                safe_edit(chat_id, status_msg.message_id, "❌ এই ZIP ফাইলের ভেতর কোনো <code>.py</code> বা <code>.js</code> ফাইল পাওয়া যায়নি!")
                return

            file_id = upsert_user_file(user_id, file_name, "zip", work_dir_rel, entry_file)
            backup_zip = os.path.join(BACKUPS_DIR, f"{file_id}_orig.zip")
            with open(backup_zip, "wb") as bf:
                bf.write(content)
        else:
            entry_file = file_name
            file_path = os.path.join(work_dir, file_name)
            with open(file_path, "wb") as f:
                f.write(content)

            file_id = upsert_user_file(user_id, file_name, file_type, work_dir_rel, entry_file)
            backup_single = os.path.join(BACKUPS_DIR, f"{file_id}_orig_{os.path.basename(entry_file)}")
            with open(backup_single, "wb") as bf:
                bf.write(content)

        trigger_async_backup(f"uploaded:{file_name}")
        Thread(
            target=launch_and_monitor,
            args=(file_id, chat_id, status_msg.message_id),
            daemon=True,
        ).start()

    except Exception as e:
        logger.error(f"Upload error: {e}", exc_info=True)
        safe_edit(chat_id, status_msg.message_id, f"❌ ফাইল প্রসেস করতে সমস্যা হয়েছে:\n<code>{html.escape(str(e))}</code>")


@bot.message_handler(func=lambda m: True, content_types=["text"])
def handle_text(message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    text = (message.text or "").strip()

    if not is_authorized(user_id):
        safe_send(chat_id, f"🔒 <b>Access Denied!</b>\nঅ্যাক্সেস পেতে Owner-কে আপনার ID দিন: <code>{user_id}</code>")
        return

    if text == "🚀 Upload File":
        with STATE_LOCK:
            user_states.pop(user_id, None)
        safe_send(
            chat_id,
            "📤 <b>এখন আপনার <code>.py</code>, <code>.js</code> অথবা <code>.zip</code> ফাইল সরাসরি মেসেজে পাঠান।</b>\n\n"
            "ফাইল পাঠালেই অটো মডিউল ইনস্টল হয়ে আলাদা আইসোলেটেড প্রসেসে বট চালু হয়ে যাবে!",
        )
        return

    if text == "📁 Check Files":
        with STATE_LOCK:
            user_states.pop(user_id, None)
        markup, msg_text = build_check_files_markup(user_id)
        safe_send(chat_id, msg_text, reply_markup=markup)
        return

    if text == "👥 Manage Access" and is_owner(user_id):
        with STATE_LOCK:
            user_states.pop(user_id, None)
        txt, mk = build_access_mgmt_ui()
        safe_send(chat_id, txt, reply_markup=mk)
        return

    with STATE_LOCK:
        state = user_states.get(user_id)

    if state and state.get("action") == "await_add_access" and is_owner(user_id):
        raw_ids = [tok for tok in re.split(r"[\s,;]+", text) if tok]
        valid_ids = []
        for tok in raw_ids:
            if tok.lstrip("-").isdigit():
                uid_val = int(tok)
                if uid_val > 0 and uid_val != OWNER_ID:
                    valid_ids.append(uid_val)
        if not valid_ids:
            safe_send(chat_id, "⚠️ সঠিক Telegram User ID সংখ্যায় লিখুন! (যেমন: <code>123456789</code>)")
            return
        with STATE_LOCK:
            user_states.pop(user_id, None)
        for uid_val in valid_ids:
            add_allowed_user_db(uid_val, user_id)
            try:
                safe_send(uid_val, "🎉 <b>অভিনন্দন!</b> Bot Owner আপনাকে এই হোস্টিং বট ব্যবহার করার Access দিয়েছেন!\n/start দিয়ে শুরু করুন।")
            except Exception:
                pass
        trigger_async_backup("access_added")
        txt, mk = build_access_mgmt_ui()
        added_str = ", ".join(f"<code>{u}</code>" for u in valid_ids)
        safe_send(chat_id, f"✅ Access দেওয়া হয়েছে: {added_str}\n\n{txt}", reply_markup=mk)
        return

    if state and state.get("action") == "await_token":
        file_id = state.get("file_id")
        if ":" not in text or len(text) < 20 or " " in text:
            safe_send(
                chat_id,
                "⚠️ এটা সঠিক Bot Token মনে হচ্ছে না!\nসঠিক Bot Token এমন হয়: <code>1234567890:AAF...</code>\nআবার পাঠান অথবা মেনু বাটনে ক্লিক করে বাতিল করুন।",
            )
            return
        if text == TOKEN:
            safe_send(
                chat_id,
                "⚠️ <b>এটি আপনার Hosting Bot-এর নিজের টোকেন!</b>\nহোস্ট করার জন্য অন্য একটি নতুন Bot Token পাঠান:",
            )
            return

        row = get_file_by_id_db(file_id)
        if not row or not can_manage_file(user_id, row):
            with STATE_LOCK:
                user_states.pop(user_id, None)
            safe_send(chat_id, "❌ ফাইলটি আর পাওয়া যাচ্ছে না।")
            return

        with STATE_LOCK:
            user_states.pop(user_id, None)
        _, _, file_name, _, work_dir_stored, entry_file, _ = row
        work_dir = resolve_work_dir(work_dir_stored)
        entry_path = os.path.join(work_dir, entry_file)

        with open(entry_path, "r", encoding="utf-8", errors="ignore") as f:
            code = f.read()
        new_code = replace_or_inject_token(code, text)
        with open(entry_path, "w", encoding="utf-8") as f:
            f.write(new_code)

        trigger_async_backup(f"token_updated:{file_name}")
        status_msg = safe_send(
            chat_id,
            f"🔑 <b>Bot Token ফাইলে আপডেট করা হয়েছে!</b>\n🚀 <code>{html.escape(file_name)}</code> চালু করা হচ্ছে...",
        )
        Thread(
            target=launch_and_monitor,
            args=(file_id, chat_id, status_msg.message_id),
            daemon=True,
        ).start()
        return

    safe_send(
        chat_id,
        "👇 নিচের মেনু ব্যবহার করুন অথবা সরাসরি একটি বট ফাইল (<code>.py</code> / <code>.js</code> / <code>.zip</code>) পাঠান।",
        reply_markup=get_main_menu_markup(user_id),
    )


# --- Callback Query Handler ---
@bot.callback_query_handler(func=lambda call: True)
def handle_callbacks(call):
    user_id = call.from_user.id
    chat_id = call.message.chat.id
    msg_id = call.message.message_id
    data = call.data or ""

    if not is_authorized(user_id):
        bot.answer_callback_query(call.id, "🔒 Access Denied!", show_alert=True)
        return

    try:
        # Owner Access Management Callbacks
        if data == "acc_home":
            if not is_owner(user_id):
                bot.answer_callback_query(call.id, "🔒 Owner Only!", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            txt, mk = build_access_mgmt_ui()
            safe_edit(chat_id, msg_id, txt, reply_markup=mk)
            return

        if data == "acc_add":
            if not is_owner(user_id):
                bot.answer_callback_query(call.id, "🔒 Owner Only!", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            with STATE_LOCK:
                user_states[user_id] = {"action": "await_add_access"}
            mk = types.InlineKeyboardMarkup()
            mk.add(types.InlineKeyboardButton("❌ Cancel", callback_data="acc_cancel"))
            safe_edit(
                chat_id,
                msg_id,
                "👤 <b>ADD BOT ACCESS</b>\n━━━━━━━━━━━━━━━━━━━━━━\nযেই ইউজারকে Access দিতে চান তার <b>Telegram User ID</b> লিখে পাঠান (একাধিক দিতে চাইলে স্পেস বা নতুন লাইন দিয়ে লিখুন):",
                reply_markup=mk,
            )
            return

        if data == "acc_cancel":
            if not is_owner(user_id):
                return
            bot.answer_callback_query(call.id)
            with STATE_LOCK:
                user_states.pop(user_id, None)
            txt, mk = build_access_mgmt_ui()
            safe_edit(chat_id, msg_id, txt, reply_markup=mk)
            return

        if data.startswith("acc_del:"):
            if not is_owner(user_id):
                bot.answer_callback_query(call.id, "🔒 Owner Only!", show_alert=True)
                return
            target_uid = int(data.split(":")[1])
            remove_allowed_user_db(target_uid)
            trigger_async_backup(f"access_removed:{target_uid}")
            bot.answer_callback_query(call.id, f"Removed {target_uid}")
            txt, mk = build_access_mgmt_ui()
            safe_edit(chat_id, msg_id, f"🗑️ ইউজার <code>{target_uid}</code>-এর Access বাতিল করা হয়েছে!\n\n{txt}", reply_markup=mk)
            return

        # File List & Controls
        if data == "flist":
            bot.answer_callback_query(call.id)
            markup, msg_text = build_check_files_markup(user_id)
            safe_edit(chat_id, msg_id, msg_text, reply_markup=markup)
            return

        if data.startswith("finfo:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return

            bot.answer_callback_query(call.id)
            _, f_owner, file_name, file_type, _, _, _ = row
            running = is_bot_running(file_id)
            status_txt = "🟢 Running" if running else "🔴 Stopped"
            pid_txt = f"\n🆔 <b>PID:</b> <code>{bot_scripts[file_id]['process'].pid}</code>" if running and file_id in bot_scripts else ""
            owner_txt = f"\n👤 <b>Uploaded By:</b> <code>{f_owner}</code>" if is_owner(user_id) else ""

            safe_edit(
                chat_id,
                msg_id,
                f"📄 <b>File:</b> <code>{html.escape(file_name)}</code>\n"
                f"📦 <b>Type:</b> <code>{file_type.upper()}</code>\n"
                f"🚦 <b>Status:</b> {status_txt}{pid_txt}{owner_txt}",
                reply_markup=build_file_control_markup(file_id),
            )
            return

        if data.startswith("flogs:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            _, log_body = read_hosted_bot_logs(row, max_chars=3000)
            running = is_bot_running(file_id)
            st_txt = "🟢 Running" if running else "🔴 Stopped"
            mk = types.InlineKeyboardMarkup(row_width=2)
            mk.add(
                types.InlineKeyboardButton("🔄 Refresh Logs", callback_data=f"flogs:{file_id}"),
                types.InlineKeyboardButton("📥 Download Log", callback_data=f"flogs_dl:{file_id}"),
            )
            mk.add(types.InlineKeyboardButton("🔙 Back", callback_data=f"finfo:{file_id}"))
            safe_edit(
                chat_id,
                msg_id,
                f"📜 <b>BOT LOGS: <code>{html.escape(row[2])}</code></b> ({st_txt})\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n{log_body}",
                reply_markup=mk,
            )
            return

        if data.startswith("flogs_dl:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            work_dir = resolve_work_dir(row[4])
            log_path = os.path.join(work_dir, "hosted_bot.log")
            if not os.path.exists(log_path) or os.path.getsize(log_path) == 0:
                bot.answer_callback_query(call.id, "লগ ফাইল খালি বা এখনও তৈরি হয়নি!", show_alert=True)
                return
            bot.answer_callback_query(call.id, "📥 Sending log file...")
            with open(log_path, "rb") as lf:
                bot.send_document(chat_id, lf, visible_file_name=f"{row[2]}_log.txt", caption=f"📜 <b>Logs:</b> <code>{html.escape(row[2])}</code>", parse_mode="HTML")
            return

        if data.startswith("fstart:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            bot.answer_callback_query(call.id, "▶️ Starting...")
            status_msg = safe_send(chat_id, f"⏳ <code>{html.escape(row[2])}</code> চালু করা হচ্ছে...")
            Thread(
                target=launch_and_monitor,
                args=(file_id, chat_id, status_msg.message_id),
                daemon=True,
            ).start()
            return

        if data.startswith("fstop:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            stop_bot_process(file_id, mark_stopped_in_db=True)
            trigger_async_backup(f"stopped:{row[2]}")
            bot.answer_callback_query(call.id, "🛑 Stopped!")
            safe_edit(
                chat_id,
                msg_id,
                f"📄 <b>File:</b> <code>{html.escape(row[2])}</code>\n🚦 <b>Status:</b> 🔴 Stopped",
                reply_markup=build_file_control_markup(file_id),
            )
            return

        if data.startswith("frst_warn:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            markup = types.InlineKeyboardMarkup(row_width=2)
            markup.add(
                types.InlineKeyboardButton("✅ Yes, Reset & Restart", callback_data=f"frst_ok:{file_id}"),
                types.InlineKeyboardButton("❌ Cancel", callback_data=f"finfo:{file_id}"),
            )
            safe_edit(
                chat_id,
                msg_id,
                f"⚠️ <b>সতর্কতা (Full Restart Warning)!</b>\n\n"
                f"📄 <b>File:</b> <code>{html.escape(row[2])}</code>\n\n"
                f"আপনি যদি <b>Full Restart</b> করেন, তাহলে এই হোস্ট করা বটটির <b>সমস্ত ডাটা</b> (Database, JSON, Log, Session) মুছে যাবে এবং বটটি একদম নতুন ডাটা দিয়ে শুরু হবে।\n"
                f"<i>(আপনার মেইন হোস্টিং বটের কোনো ক্ষতি হবে না)</i>\n\n"
                f"আপনি কি নিশ্চিত?",
                reply_markup=markup,
            )
            return

        if data.startswith("frst_ok:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            bot.answer_callback_query(call.id, "🔄 Resetting & Restarting...")
            safe_edit(chat_id, msg_id, f"🔄 <code>{html.escape(row[2])}</code> রিসেট করা হচ্ছে...")
            Thread(
                target=perform_full_restart_with_reset,
                args=(file_id, chat_id, msg_id),
                daemon=True,
            ).start()
            return

        if data.startswith("fdel:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            if not row or not can_manage_file(user_id, row):
                bot.answer_callback_query(call.id, "❌ File not found!", show_alert=True)
                return
            stop_bot_process(file_id, mark_stopped_in_db=True)
            work_dir = resolve_work_dir(row[4])
            if work_dir and os.path.exists(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
            for bfile in (
                os.path.join(BACKUPS_DIR, f"{file_id}_orig.zip"),
                os.path.join(BACKUPS_DIR, f"{file_id}_orig_{os.path.basename(row[5])}"),
            ):
                if os.path.exists(bfile):
                    os.remove(bfile)
            delete_file_db(file_id)
            trigger_async_backup(f"deleted:{row[2]}")
            bot.answer_callback_query(call.id, "🗑️ File Deleted!")
            markup, msg_text = build_check_files_markup(user_id)
            safe_edit(chat_id, msg_id, f"🗑️ <b><code>{html.escape(row[2])}</code> ডিলিট করা হয়েছে।</b>\n\n" + msg_text, reply_markup=markup)
            return

        if data.startswith("autofix:"):
            file_id = int(data.split(":")[1])
            row = get_file_by_id_db(file_id)
            with STATE_LOCK:
                fixed_code = pending_fixes.pop(file_id, None)
            if not row or not can_manage_file(user_id, row) or not fixed_code:
                bot.answer_callback_query(call.id, "❌ Fix data expired, please re-upload.", show_alert=True)
                return
            work_dir = resolve_work_dir(row[4])
            entry_path = os.path.join(work_dir, row[5])
            with open(entry_path, "w", encoding="utf-8") as f:
                f.write(fixed_code)
            trigger_async_backup(f"autofix:{row[2]}")
            bot.answer_callback_query(call.id, "🔧 Fixed! Starting...")
            safe_edit(chat_id, msg_id, f"🔧 <b>কোড অটো-ফিক্স করা হয়েছে!</b>\n🚀 <code>{html.escape(row[2])}</code> চালু করা হচ্ছে...")
            Thread(
                target=launch_and_monitor,
                args=(file_id, chat_id, msg_id),
                daemon=True,
            ).start()
            return

    except Exception as e:
        logger.error(f"Callback error ({data}): {e}", exc_info=True)
        try:
            bot.answer_callback_query(call.id, "⚠️ একটি সমস্যা হয়েছে, আবার চেষ্টা করুন।")
        except Exception:
            pass


# --- Auto-Resume Hosted Bots & Graceful Shutdown ---
def auto_resume_hosted_bots():
    rows = get_all_files_db()
    resumed = []
    for row in rows:
        file_id, f_owner, file_name, _, _, _, was_running = row
        if was_running == 1 and not is_bot_running(file_id):
            launch_and_monitor(file_id, f_owner or OWNER_ID, status_msg_id=None, silent_auto_resume=True)
            resumed.append(file_name)
    if resumed:
        names = "\n".join(f"• <code>{html.escape(n)}</code>" for n in resumed)
        safe_send(
            OWNER_ID,
            f"🔄 <b>সার্ভার রিস্টার্টের পর অটো-রিস্টোর সম্পন্ন!</b>\n\n"
            f"আগে চালু থাকা বটগুলো আবার চালু করা হয়েছে:\n{names}",
        )


def graceful_shutdown(signum=None, frame=None):
    global shutting_down
    if shutting_down:
        return
    shutting_down = True
    logger.info(f"Shutdown signal received ({signum}). Safely stopping hosted bots & saving backup...")

    for fid in list(bot_scripts.keys()):
        stop_bot_process(fid, mark_stopped_in_db=False)

    if BACKUP_CHANNEL_ID and (get_all_files_db() or get_allowed_users_db()):
        backup_to_telegram("shutdown_safe")

    if signum is not None:
        sys.exit(0)


signal.signal(signal.SIGTERM, graceful_shutdown)
signal.signal(signal.SIGINT, graceful_shutdown)
atexit.register(graceful_shutdown)


if __name__ == "__main__":
    logger.info("Starting 24/7 Hosting Bot...")
    keep_alive()
    time.sleep(1)

    restored = restore_from_telegram()
    if restored:
        logger.info("Cloud backup restored successfully.")

    Thread(target=periodic_backup_worker, daemon=True).start()
    Thread(target=auto_resume_hosted_bots, daemon=True).start()

    try:
        bot.remove_webhook()
    except Exception:
        pass

    while not shutting_down:
        try:
            bot.infinity_polling(timeout=60, long_polling_timeout=30, skip_pending=True)
        except Exception as e:
            if shutting_down:
                break
            logger.error(f"Polling error (restarting in 5s): {e}")
            time.sleep(5)