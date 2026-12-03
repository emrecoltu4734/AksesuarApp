"""Türkiye telefon numaraları için normalleştirme ve WhatsApp linki."""

import re
from urllib.parse import quote


def normalize_tr_phone(raw: str | None) -> str:
    """Numarayı '90XXXXXXXXXX' biçimine (yalnızca rakam, 12 hane) çevirir.

    Tanınmayan biçimlerde boş string döner; uydurma numara üretmez.
    Örnekler: '0532 123 45 67', '+90 (532) 123-45-67', '5321234567'.
    """
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0090"):
        digits = digits[2:]
    if len(digits) == 12 and digits.startswith("90"):
        national = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        national = digits[1:]
    elif len(digits) == 10:
        national = digits
    else:
        return ""
    # Türkiye'de alan/operatör kodu 0 ile başlamaz (0 ön ektir).
    if national[0] == "0":
        return ""
    return "90" + national


def is_mobile(normalized: str) -> bool:
    """Türk cep numaraları 5 ile başlar (90 5xx ...)."""
    return len(normalized) == 12 and normalized.startswith("905")


def format_display(normalized: str) -> str:
    """'905321234567' -> '0532 123 45 67'."""
    if len(normalized) != 12:
        return normalized
    n = normalized[2:]
    return f"0{n[0:3]} {n[3:6]} {n[6:8]} {n[8:10]}"


def whatsapp_url(normalized: str, text: str = "") -> str:
    """Mesajı hazır dolu WhatsApp linki. Gönderme işini kullanıcı yapar."""
    if not normalized:
        return ""
    url = f"https://wa.me/{normalized}"
    if text:
        url += "?text=" + quote(text)
    return url


def tel_url(normalized: str) -> str:
    return f"tel:+{normalized}" if normalized else ""
