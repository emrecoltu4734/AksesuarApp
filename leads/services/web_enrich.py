"""Firmanın kendi web sitesinden Instagram hesabı ve iletişim numarası bulma.

Güvenlik ve nezaket kuralları:
- Yalnızca http/https ve 80/443 portları; özel/yerel IP adreslerine istek yok
  (SSRF koruması). Yönlendirmeler tek tek kontrol edilir.
- robots.txt'nin yasakladığı sayfalara gidilmez.
- Zaman aşımı ve boyut sınırı var; yalnızca HTML okunur.
- Sayfa içeriği yalnızca link ayrıştırmak için kullanılır, talimat olarak
  yorumlanmaz.

Not: DNS kontrolü ile bağlantı arasında adres değişebilir (DNS rebinding).
Tek kullanıcılı yerel araç için kabul edilebilir bir kalan risk; çok kullanıcılı
sunucuya geçerken ağ seviyesinde çıkış filtresi eklenmeli.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from django.conf import settings

from . import instagram, phone

logger = logging.getLogger(__name__)

MAX_REDIRECTS = 3
MAX_EXTRA_PAGES = 2
CONTACT_HINTS = ("iletisim", "iletişim", "contact", "hakkimizda", "hakkımızda", "about", "bize-ulasin")

_IG_TEXT_RE = re.compile(r"(?:https?://)?(?:www\.)?instagram\.com/[A-Za-z0-9._]{1,30}", re.I)
_WA_RE = re.compile(r"(?:wa\.me/|api\.whatsapp\.com/send\?phone=)(\+?\d{10,15})", re.I)


class FetchError(Exception):
    pass


@dataclass
class EnrichmentResult:
    instagram_usernames: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)  # normalize edilmiş
    whatsapp_phones: list[str] = field(default_factory=list)
    fit_keywords: list[str] = field(default_factory=list)
    pages_checked: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def tr_lower(text: str) -> str:
    """Türkçe'ye uygun küçük harf: 'İ'->'i', 'I'->'ı'."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def find_keywords(html: str, words: list[str]) -> set[str]:
    """Sayfa metninde geçen uyum kelimelerini döner (Türkçe harf duyarsız)."""
    if not words:
        return set()
    text = tr_lower(BeautifulSoup(html, "html.parser").get_text(" "))
    text = re.sub(r"\s+", " ", text)
    found = set()
    for word in words:
        w = tr_lower(word.strip())
        if w and re.search(r"(?<!\w)" + re.escape(w), text):
            found.add(word.strip())
    return found


# --- Güvenli istek ----------------------------------------------------------


def _check_url_is_public(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise FetchError("Yalnızca http/https adresleri taranır.")
    if parsed.username or parsed.password:
        raise FetchError("Kullanıcı adı/şifre içeren adresler taranmaz.")
    host = parsed.hostname
    if not host:
        raise FetchError("Geçersiz adres.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if port not in (80, 443):
        raise FetchError("Standart dışı port taranmaz.")
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise FetchError(f"Alan adı çözümlenemedi: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise FetchError("Özel/yerel ağ adreslerine istek yapılmaz.")


def _get(url: str, session: requests.Session) -> tuple[str, str]:
    """Yönlendirmeleri tek tek doğrulayarak HTML getirir. (son_url, html) döner."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        _check_url_is_public(current)
        resp = session.get(
            current,
            allow_redirects=False,
            stream=True,
            timeout=settings.WEB_FETCH_TIMEOUT_SECONDS,
            headers={"User-Agent": settings.WEB_FETCH_USER_AGENT, "Accept": "text/html"},
        )
        try:
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location")
                if not location:
                    raise FetchError("Yönlendirme adresi yok.")
                current = urljoin(current, location)
                continue
            if resp.status_code >= 400:
                raise FetchError(f"Sayfa açılamadı ({resp.status_code}).")
            ctype = resp.headers.get("Content-Type", "")
            if "html" not in ctype.lower() and "text/plain" not in ctype.lower():
                raise FetchError("HTML olmayan içerik atlandı.")
            chunks, size = [], 0
            for chunk in resp.iter_content(chunk_size=16384):
                size += len(chunk)
                if size > settings.WEB_FETCH_MAX_BYTES:
                    break  # sınır: ilk kısım yeterli, gerisi okunmaz
                chunks.append(chunk)
            encoding = resp.encoding or "utf-8"
            return current, b"".join(chunks).decode(encoding, errors="replace")
        finally:
            resp.close()
    raise FetchError("Çok fazla yönlendirme.")


def _robots_allows(url: str, session: requests.Session) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = RobotFileParser()
    try:
        _check_url_is_public(robots_url)
        resp = session.get(
            robots_url,
            timeout=settings.WEB_FETCH_TIMEOUT_SECONDS,
            headers={"User-Agent": settings.WEB_FETCH_USER_AGENT},
            allow_redirects=False,
        )
    except (requests.RequestException, FetchError):
        return True  # robots.txt okunamıyorsa standart davranış: izin var
    if resp.status_code in (401, 403):
        return False
    if resp.status_code >= 400 or resp.status_code in (301, 302, 303, 307, 308):
        return True
    parser.parse(resp.text[: settings.WEB_FETCH_MAX_BYTES].splitlines())
    return parser.can_fetch(settings.WEB_FETCH_USER_AGENT, url)


# --- Ayrıştırma -------------------------------------------------------------


def extract_contacts(html: str, base_url: str) -> tuple[set[str], set[str], set[str], list[str]]:
    """HTML'den (instagram adları, telefonlar, whatsapp numaraları, iletişim sayfası linkleri)."""
    soup = BeautifulSoup(html, "html.parser")
    igs: set[str] = set()
    phones: set[str] = set()
    wa_phones: set[str] = set()
    contact_links: list[str] = []
    base_host = (urlparse(base_url).hostname or "").lower()

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        lower = href.lower()
        if "instagram.com" in lower or "instagr.am" in lower:
            user = instagram.username_from_url(href)
            if user:
                igs.add(user)
        elif lower.startswith("tel:"):
            num = phone.normalize_tr_phone(href[4:])
            if num:
                phones.add(num)
        else:
            m = _WA_RE.search(href)
            if m:
                num = phone.normalize_tr_phone(m.group(1))
                if num:
                    wa_phones.add(num)
                continue
            full = urljoin(base_url, href)
            parsed = urlparse(full)
            if (parsed.hostname or "").lower() == base_host and any(
                h in (parsed.path.lower() + " " + a.get_text(" ", strip=True).lower())
                for h in CONTACT_HINTS
            ):
                clean = full.split("#")[0]
                if clean not in contact_links and clean.rstrip("/") != base_url.rstrip("/"):
                    contact_links.append(clean)

    # Link olarak değil düz metin olarak yazılmış Instagram adresleri
    for match in _IG_TEXT_RE.findall(soup.get_text(" ")):
        user = instagram.username_from_url(match)
        if user:
            igs.add(user)

    return igs, phones, wa_phones, contact_links


def enrich(
    website: str,
    session: requests.Session | None = None,
    fit_words: list[str] | None = None,
) -> EnrichmentResult:
    result = EnrichmentResult()
    if not website:
        result.errors.append("Web sitesi yok.")
        return result
    if not re.match(r"^https?://", website, re.I):
        website = "https://" + website

    # Web sitesi zaten bir Instagram profiliyse doğrudan al.
    direct = instagram.username_from_url(website)
    if direct:
        result.instagram_usernames.append(direct)
        return result

    http = session or requests.Session()
    to_visit = [website]
    igs: set[str] = set()
    phones: set[str] = set()
    wa_phones: set[str] = set()
    fits: set[str] = set()

    while to_visit and len(result.pages_checked) < 1 + MAX_EXTRA_PAGES:
        url = to_visit.pop(0)
        try:
            if not _robots_allows(url, http):
                result.errors.append(f"robots.txt izin vermiyor: {url}")
                continue
            final_url, html = _get(url, http)
        except FetchError as exc:
            result.errors.append(f"{url}: {exc}")
            continue
        except requests.RequestException as exc:
            logger.info("Web sitesi okunamadı %s: %s", url, exc)
            result.errors.append(f"{url}: bağlantı hatası")
            continue
        result.pages_checked.append(final_url)
        page_igs, page_phones, page_wa, contact_links = extract_contacts(html, final_url)
        igs |= page_igs
        phones |= page_phones
        wa_phones |= page_wa
        fits |= find_keywords(html, fit_words or [])
        if len(result.pages_checked) == 1:
            to_visit.extend(contact_links[:MAX_EXTRA_PAGES])

    result.instagram_usernames = sorted(igs)
    result.phones = sorted(phones)
    result.whatsapp_phones = sorted(wa_phones)
    result.fit_keywords = sorted(fits)
    return result
