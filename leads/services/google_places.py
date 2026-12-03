"""Google Places API (New) istemcisi: metin araması ve yer detayı.

Uç noktalar ve alan adları Places API (New) içindir. Bu kod yazılırken resmi
doküman bu ortamdan açılamadı; ilk gerçek anahtarla deneme sırasında
https://developers.google.com/maps/documentation/places/web-service/text-search
sayfasıyla karşılaştırın. Değişirse yalnızca bu dosyayı güncellemek yeter.

Kullanım kuralı notu: dönen içerik (isim, telefon, adres, web sitesi...)
ekranda gösterilir, veritabanına yazılmaz. Yalnızca Place ID saklanır.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import requests
from django.conf import settings

from . import phone, quota

logger = logging.getLogger(__name__)

SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"

# Hangi alanların döneceğini (ve faturalandırılacağını) belirler.
PLACE_FIELDS = [
    "id",
    "displayName",
    "formattedAddress",
    "nationalPhoneNumber",
    "internationalPhoneNumber",
    "websiteUri",
    "rating",
    "userRatingCount",
    "businessStatus",
    "googleMapsUri",
]
SEARCH_FIELD_MASK = ",".join([f"places.{f}" for f in PLACE_FIELDS] + ["nextPageToken"])
DETAILS_FIELD_MASK = ",".join(PLACE_FIELDS)

PAGE_SIZE = 20
TIMEOUT_SECONDS = 15


class PlacesError(Exception):
    """Kullanıcıya gösterilebilir Türkçe hata mesajı taşır."""


class NotConfigured(PlacesError):
    pass


@dataclass
class Place:
    place_id: str
    name: str
    address: str = ""
    phone: str = ""  # normalize edilmiş: 90XXXXXXXXXX
    website: str = ""
    rating: float | None = None
    rating_count: int = 0
    business_status: str = ""
    maps_url: str = ""

    @property
    def phone_display(self) -> str:
        return phone.format_display(self.phone)

    @property
    def is_mobile(self) -> bool:
        return phone.is_mobile(self.phone)

    @property
    def is_closed_permanently(self) -> bool:
        return self.business_status == "CLOSED_PERMANENTLY"


@dataclass
class SearchResult:
    places: list[Place] = field(default_factory=list)
    next_page_token: str = ""


def _parse_place(data: dict) -> Place:
    raw_phone = data.get("internationalPhoneNumber") or data.get("nationalPhoneNumber") or ""
    return Place(
        place_id=data.get("id", ""),
        name=(data.get("displayName") or {}).get("text", ""),
        address=data.get("formattedAddress", ""),
        phone=phone.normalize_tr_phone(raw_phone),
        website=data.get("websiteUri", ""),
        rating=data.get("rating"),
        rating_count=data.get("userRatingCount") or 0,
        business_status=data.get("businessStatus", ""),
        maps_url=data.get("googleMapsUri", ""),
    )


def _headers(field_mask: str) -> dict:
    key = settings.GOOGLE_PLACES_API_KEY
    if not key:
        raise NotConfigured(
            "Google API anahtarı tanımlı değil. .env dosyasına GOOGLE_PLACES_API_KEY ekleyin."
        )
    return {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": key,
        "X-Goog-FieldMask": field_mask,
    }


def _raise_for_response(resp: requests.Response) -> None:
    if resp.ok:
        return
    try:
        message = resp.json().get("error", {}).get("message", "")
    except ValueError:
        message = ""
    logger.warning("Google Places hata %s: %s", resp.status_code, message)
    if resp.status_code == 429:
        raise PlacesError("Google istek sınırına takıldı. Biraz bekleyip tekrar deneyin.")
    if resp.status_code in (401, 403):
        raise PlacesError(
            "Google anahtarı reddedildi. Anahtarın doğru olduğunu, Places API (New) "
            f"hizmetinin açık ve faturalandırmanın etkin olduğunu kontrol edin. ({message})"
        )
    raise PlacesError(f"Google araması başarısız oldu ({resp.status_code}). {message}".strip())


def search(query: str, page_token: str = "", session: requests.Session | None = None) -> SearchResult:
    """Metin araması: örn. 'şal toptancısı Bursa'."""
    headers = _headers(SEARCH_FIELD_MASK)
    body: dict = {
        "textQuery": query,
        "languageCode": "tr",
        "regionCode": "TR",
        "pageSize": PAGE_SIZE,
    }
    if page_token:
        body["pageToken"] = page_token

    quota.reserve("text_search")
    http = session or requests
    try:
        resp = http.post(SEARCH_URL, json=body, headers=headers, timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        logger.warning("Google Places bağlantı hatası: %s", exc)
        raise PlacesError("Google'a bağlanılamadı. İnternet bağlantısını kontrol edin.") from exc
    _raise_for_response(resp)
    data = resp.json()
    return SearchResult(
        places=[_parse_place(p) for p in data.get("places", []) if p.get("id")],
        next_page_token=data.get("nextPageToken", ""),
    )


def details(place_id: str, session: requests.Session | None = None) -> Place:
    """Kayıtlı bir adayın güncel bilgilerini canlı çeker."""
    headers = _headers(DETAILS_FIELD_MASK)
    quota.reserve("place_details")
    http = session or requests
    try:
        resp = http.get(
            DETAILS_URL.format(place_id=requests.utils.quote(place_id, safe="")),
            headers=headers,
            params={"languageCode": "tr", "regionCode": "TR"},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        logger.warning("Google Places bağlantı hatası: %s", exc)
        raise PlacesError("Google'a bağlanılamadı. İnternet bağlantısını kontrol edin.") from exc
    _raise_for_response(resp)
    return _parse_place(resp.json())
