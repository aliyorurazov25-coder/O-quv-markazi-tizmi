"""
O'quv markazi tizimi — Django sozlamalari.

Barcha maxfiy va muhitga bog'liq qiymatlar .env faylidan o'qiladi (namuna: .env.example).
"""
import os
import sys
from pathlib import Path

from django.contrib.messages import constants as messages
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# override=True: .env fayli doim ustun. Aks holda VS Code kabi muhitlar .env ni o'z parseri bilan
# noto'g'ri o'qib (masalan, apostrofli qiymatlar), buzilgan qiymatni oldindan berib qo'yishi mumkin.
load_dotenv(BASE_DIR / ".env", override=True)


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [x.strip() for x in str(env(name, default)).split(",") if x.strip()]


# --- Xavfsizlik ---------------------------------------------------------------
SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY:
    # Taxmin qilinadigan standart kalit bilan ishlashdan ko'ra ishga tushmagan ma'qul.
    raise ImproperlyConfigured(
        "SECRET_KEY topilmadi. `python run.py` ni ishga tushiring (u .env ni avtomatik yaratadi) "
        "yoki .env.example dan nusxa olib, SECRET_KEY ni to'ldiring."
    )

DEBUG = env_bool("DEBUG", False)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "")

# HTTPS ortida ishlaganda yoqiladi (nginx + sertifikat)
USE_HTTPS = env_bool("USE_HTTPS", False)
if env_bool("TRUST_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = USE_HTTPS
CSRF_COOKIE_SECURE = USE_HTTPS
SECURE_SSL_REDIRECT = USE_HTTPS
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30 if USE_HTTPS else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Sessiya: 8 soat, brauzer yopilganda tugaydi (umumiy kompyuterlar uchun muhim)
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SAMESITE = "Lax"

# --- Ilovalar -----------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "accounts",
    "center",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.ForcePasswordChangeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "center.context_processors.navigation",
            ],
        },
    },
]

# --- Ma'lumotlar bazasi -------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_ENGINE = env("DB_ENGINE", "sqlite").strip().lower()

if DB_ENGINE == "mssql":
    # Microsoft SQL Server. DB_USER bo'sh bo'lsa — Windows Authentication (parol saqlanmaydi).
    DATABASES = {
        "default": {
            "ENGINE": "mssql",
            "NAME": env("DB_NAME", "OquvMarkazi"),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", ""),
            "USER": env("DB_USER", ""),
            "PASSWORD": env("DB_PASSWORD", ""),
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {
                "driver": env("DB_DRIVER", "ODBC Driver 18 for SQL Server"),
                # Lokal server o'z-o'zidan imzolangan sertifikat ishlatadi. Internetdagi serverda
                # haqiqiy sertifikat o'rnatib, TrustServerCertificate=no qiling.
                "extra_params": env("DB_EXTRA_PARAMS", "TrustServerCertificate=yes"),
            },
            "TEST": {"NAME": "test_" + env("DB_NAME", "OquvMarkazi"), "COLLATION": "Latin1_General_100_CI_AS"},
        }
    }
elif DB_ENGINE == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": env("DB_PATH", str(DATA_DIR / "markaz.sqlite3")),
            "OPTIONS": {
                # WAL — bir vaqtda o'qish/yozishda qulflanishni kamaytiradi
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
                "transaction_mode": "IMMEDIATE",
                "timeout": 20,
            },
        }
    }
else:
    raise ImproperlyConfigured(f"DB_ENGINE noto'g'ri: {DB_ENGINE!r}. 'sqlite' yoki 'mssql' bo'lishi kerak.")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Autentifikatsiya ---------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "accounts:login"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Kirish urinishlarini cheklash: faqat MUVAFFAQIYATSIZ urinishlar sanaladi
LOGIN_MAX_FAILURES = int(env("LOGIN_MAX_FAILURES", 5))        # bitta login + IP uchun
LOGIN_MAX_FAILURES_PER_IP = int(env("LOGIN_MAX_FAILURES_PER_IP", 50))  # butun IP uchun
LOGIN_LOCKOUT_MINUTES = int(env("LOGIN_LOCKOUT_MINUTES", 15))
ALLOW_REGISTRATION = env_bool("ALLOW_REGISTRATION", True)
TRUST_PROXY = env_bool("TRUST_PROXY", False)

# --- Biznes sozlamalari -------------------------------------------------------
# O'qituvchi necha kun orqaga davomatni tahrirlay oladi (admin uchun cheklov yo'q)
ATTENDANCE_EDIT_DAYS = int(env("ATTENDANCE_EDIT_DAYS", 3))
CENTER_NAME = env("CENTER_NAME", "O'quv markazi")

# --- Kesh (rate limit uchun) --------------------------------------------------
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# --- Til va vaqt --------------------------------------------------------------
LANGUAGE_CODE = "uz"
LANGUAGES = [("uz", "O'zbek")]
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True

# --- Statik fayllar -----------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Production: fayl nomlariga hash qo'shiladi (brauzer keshi to'g'ri yangilanadi). Testda — oddiy saqlash.
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if (DEBUG or TESTING)
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

MESSAGE_TAGS = {messages.ERROR: "error"}

# --- Loglar -------------------------------------------------------------------
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"std": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "std"},
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": LOG_DIR / "app.log",
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 5,
            "encoding": "utf-8",
            "formatter": "std",
        },
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
    "loggers": {"django.server": {"level": "WARNING"}},
}
