"""
O'quv markazi tizimini ishga tushirish.

    python run.py              — serverni ishga tushiradi va brauzerni ochadi
    python run.py --no-browser — brauzerni ochmasdan

Bajariladigan qadamlar:
  1. .env bo'lmasa — tasodifiy SECRET_KEY bilan yaratadi
  2. ma'lumotlar bazasi migratsiyalari
  3. birinchi ishga tushishda admin yaratish
  4. statik fayllarni yig'ish
  5. port bandligini tekshirish (band bo'lsa — tushunarli xabar)
  6. waitress (production WSGI server) bilan ishga tushirish
"""
import os
import secrets
import socket
import sys
import threading
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

ENV_TEMPLATE = """# O'quv markazi tizimi sozlamalari. BU FAYLNI HECH KIMGA BERMANG, git'ga yuklamang.

# Sessiya va CSRF tokenlarini imzolash kaliti (avtomatik yaratilgan)
SECRET_KEY={secret}

# Markaz nomi (sahifalarda ko'rinadi)
CENTER_NAME="O'quv markazi"

# Server manzili. Faqat shu kompyuter: 127.0.0.1. Lokal tarmoqdagi boshqa kompyuterlar uchun: 0.0.0.0
HOST=127.0.0.1
PORT=8000
# Brauzerda ochiladigan manzillar (HOST=0.0.0.0 bo'lsa, kompyuter IP sini qo'shing, masalan 192.168.1.10)
ALLOWED_HOSTS=localhost,127.0.0.1

# Birinchi ishga tushishda yaratiladigan admin (birinchi kirishda parolni almashtirish majburiy)
ADMIN_LOGIN=admin
ADMIN_PASSWORD=admin123

# O'quvchilar o'zi ro'yxatdan o'ta oladimi
ALLOW_REGISTRATION=1

# Kirish cheklovi: bitta login uchun nechta xato urinishdan keyin necha daqiqaga bloklash
LOGIN_MAX_FAILURES=5
LOGIN_LOCKOUT_MINUTES=15

# O'qituvchi necha kun orqaga davomatni tahrirlay oladi
ATTENDANCE_EDIT_DAYS=3

# Faqat ishlab chiqish uchun (xato tafsilotlarini ko'rsatadi). Ishchi muhitda 0 bo'lsin!
DEBUG=0

# HTTPS orqali internetga chiqarilganda 1 qiling
USE_HTTPS=0
# nginx kabi reverse proxy ortida bo'lsa 1 qiling
TRUST_PROXY=0

# --- Ma'lumotlar bazasi ---
# sqlite — oddiy fayl (data/markaz.sqlite3), o'rnatish shart emas
# mssql  — Microsoft SQL Server (SSMS orqali boshqariladi)
DB_ENGINE=sqlite
# SQL Server sozlamalari (DB_ENGINE=mssql bo'lganda)
DB_HOST=localhost
DB_NAME=OquvMarkazi
# Bo'sh qoldirilsa — Windows Authentication (parol saqlanmaydi). SQL login uchun to'ldiring:
DB_USER=
DB_PASSWORD=
"""


def ensure_env():
    if ENV_FILE.exists():
        return
    ENV_FILE.write_text(ENV_TEMPLATE.format(secret=secrets.token_urlsafe(50)), encoding="utf-8")
    print(f"[+] Sozlamalar fayli yaratildi: {ENV_FILE}")


def port_in_use(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1" if host == "0.0.0.0" else host, port)) == 0


def main():
    ensure_env()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    sys.path.insert(0, str(BASE_DIR))

    from dotenv import load_dotenv

    load_dotenv(ENV_FILE, override=True)  # .env doim ustun (VS Code envFile buzib yubormasligi uchun)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 8000))
    url = f"http://localhost:{port}"
    open_browser = "--no-browser" not in sys.argv

    if port_in_use(host, port):
        print(f"\n[!] {port}-port band. Tizim allaqachon ishlab turgan bo'lishi mumkin: {url}")
        print("    Boshqa port kerak bo'lsa, .env faylidagi PORT ni o'zgartiring.\n")
        if open_browser:
            webbrowser.open(url)
        return 1

    import django
    from django.core.management import call_command

    django.setup()
    print("[*] Ma'lumotlar bazasi tekshirilmoqda...")
    call_command("migrate", interactive=False, verbosity=0)
    call_command("bootstrap")
    call_command("collectstatic", interactive=False, verbosity=0)

    from waitress import serve

    from config.wsgi import application

    print(f"\n  O'quv markazi tizimi ishlamoqda: {url}")
    print("  To'xtatish uchun: Ctrl+C yoki oynani yoping.\n")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=[url]).start()
    serve(application, host=host, port=port, threads=8, ident="markaz")
    return 0


if __name__ == "__main__":
    sys.exit(main())

