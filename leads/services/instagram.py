"""Instagram kullanıcı adı ayrıştırma ve link üretimi.

Bu modül Instagram'a hiçbir istek göndermez; yalnızca metin/link işler.
"""

import re
from urllib.parse import urlparse

# Instagram kullanıcı adı: harf, rakam, nokta, alt çizgi; en fazla 30 karakter.
_USERNAME_RE = re.compile(r"^(?!.*\.\.)(?!\.)[a-z0-9._]{1,30}(?<!\.)$")

# Profil olmayan yollar (gönderi, reel, keşfet vb.).
_RESERVED_PATHS = {
    "p", "reel", "reels", "tv", "stories", "explore", "accounts", "about",
    "developer", "legal", "direct", "web", "share", "s", "tags", "locations",
    "challenge", "privacy", "terms", "emails", "press", "api", "static",
}

_INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am"}


def normalize_username(raw: str | None) -> str:
    """'@Butik.Ayse', 'instagram.com/butik.ayse/', tam URL -> 'butik.ayse'.

    Geçersiz girişte boş string döner.
    """
    if not raw:
        return ""
    value = raw.strip()
    if "instagram.com" in value.lower() or "instagr.am" in value.lower():
        return username_from_url(value)
    value = value.lstrip("@").strip().strip("/").lower()
    return value if _USERNAME_RE.match(value) and value not in _RESERVED_PATHS else ""


def username_from_url(url: str) -> str:
    """Bir Instagram profil linkinden kullanıcı adını çıkarır; profil değilse ''."""
    candidate = url.strip()
    if not re.match(r"^https?://", candidate, re.I):
        candidate = "https://" + candidate.lstrip("/")
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return ""
    if (parsed.hostname or "").lower() not in _INSTAGRAM_HOSTS:
        return ""
    parts = [p for p in parsed.path.split("/") if p]
    if not parts:
        return ""
    first = parts[0].lower()
    if first in _RESERVED_PATHS:
        return ""
    return first if _USERNAME_RE.match(first) else ""


def profile_url(username: str) -> str:
    return f"https://www.instagram.com/{username}/" if username else ""


def dm_url(username: str) -> str:
    """Instagram'da bu hesapla mesaj ekranını açan link (ig.me)."""
    return f"https://ig.me/m/{username}" if username else ""
