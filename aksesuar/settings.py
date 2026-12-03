"""AksesuarApp ayarları.

Gizli değerler ve kişisel ayarlar kod içine yazılmaz; proje kökündeki `.env`
dosyasından ya da ortam değişkenlerinden okunur. Örnek için `.env.example`.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Basit .env okuyucu: KEY=VALUE satırları, # ile başlayan satırlar yorum.

    Ortamda zaten tanımlı değişkenlerin üzerine yazmaz.
    """
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "evet"}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        # Yalnızca yerel geliştirme için. Canlı ortamda DJANGO_SECRET_KEY zorunlu.
        SECRET_KEY = "dev-only-insecure-key-change-me"
    else:
        raise RuntimeError(
            "DJANGO_SECRET_KEY tanımlı değil. .env dosyasına ekleyin "
            "(bkz. README 'Kurulum')."
        )

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if h.strip()
]
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "leads",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "aksesuar.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "aksesuar.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(os.environ.get("SQLITE_PATH", BASE_DIR / "db.sqlite3")),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "tr"
TIME_ZONE = "Europe/Istanbul"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "leads:today"
LOGOUT_REDIRECT_URL = "login"

if not DEBUG:
    SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)

# --- Uygulama ayarları -------------------------------------------------------

# Google Places API (New) anahtarı. Google Cloud Console'da siz oluşturursunuz.
GOOGLE_PLACES_API_KEY = os.environ.get("GOOGLE_PLACES_API_KEY", "")

# Aylık Google API çağrı tavanı (arama + detay toplamı). Aşılınca çağrı yapılmaz.
GOOGLE_MONTHLY_CALL_LIMIT = env_int("GOOGLE_MONTHLY_CALL_LIMIT", 1000)

# Mesaj şablonlarındaki {marka} yerine yazılacak mağaza/marka adı.
BRAND_NAME = os.environ.get("BRAND_NAME", "")

# Mesaj şablonlarındaki {katalog} yerine konacak link.
CATALOG_URL = os.environ.get("CATALOG_URL", "")

# Firma web sitelerini tararken kullanılan sınırlar.
WEB_FETCH_TIMEOUT_SECONDS = env_int("WEB_FETCH_TIMEOUT_SECONDS", 8)
WEB_FETCH_MAX_BYTES = env_int("WEB_FETCH_MAX_BYTES", 1_000_000)
WEB_FETCH_USER_AGENT = os.environ.get(
    "WEB_FETCH_USER_AGENT", "AksesuarAppBot/0.1 (iletisim bilgisi arama)"
)

# Yanıt vermeyen adaylar için varsayılan takip süresi (gün).
DEFAULT_FOLLOW_UP_DAYS = env_int("DEFAULT_FOLLOW_UP_DAYS", 3)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"leads": {"handlers": ["console"], "level": "INFO"}},
}
