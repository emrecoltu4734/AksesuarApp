"""Öncelik puanı: hangi firmaya önce yazmalı?

Kural tabanlı ve açıklanabilir: her puanın yanında nedeni yazılır. Bu bir satış
olasılığı değil, "önce buna bak" sıralamasıdır. Kurallar ilk tahmindir; Rapor
ekranındaki gerçek yanıt/sipariş oranlarına göre ağırlıkları değiştirin.

Puan kırılımı (toplam 100):
- Ürün uyumu        40  (web sitesi / firma adı ürün grubunun kelimelerini içeriyor mu)
- Ulaşılabilirlik   25  (cep telefonu = WhatsApp, Instagram hesabı)
- Aktif işletme     20  (Google'daki yorum sayısı seviyesi)
- İşletme tipi      15  (perakende/butik öncelikli)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import phone
from .web_enrich import tr_lower

# Google yorum sayısı -> aktiflik seviyesi (0-3). Ham sayı saklanmaz, sadece seviye.
ACTIVITY_THRESHOLDS = [(50, 3), (10, 2), (1, 1)]

RETAIL_TYPES = {"BOUTIQUE", "RETAILER", "ONLINE"}
WHOLESALE_TYPES = {"WHOLESALER", "DISTRIBUTOR"}


@dataclass
class Score:
    total: int = 0
    reasons: list[str] = field(default_factory=list)

    def add(self, points: int, reason: str) -> None:
        self.total += points
        self.reasons.append(f"+{points} {reason}")

    @property
    def level(self) -> str:
        if self.total >= 70:
            return "Yüksek"
        if self.total >= 45:
            return "Orta"
        return "Düşük"


def level_for(total: int) -> str:
    return Score(total=total).level


def activity_level(rating_count: int | None) -> int:
    count = rating_count or 0
    for threshold, level in ACTIVITY_THRESHOLDS:
        if count >= threshold:
            return level
    return 0


def name_matches(name: str, words: list[str]) -> list[str]:
    lowered = tr_lower(name or "")
    return [w for w in words if w and tr_lower(w) in lowered]


def compute(
    *,
    name: str,
    site_words: list[str],
    fit_keywords: list[str],
    has_mobile: bool,
    has_landline: bool,
    has_instagram: bool,
    activity: int,
    business_type: str,
    from_group_search: bool,
    closed: bool = False,
) -> Score:
    score = Score()
    if closed:
        score.reasons.append("Kalıcı olarak kapalı")
        return score

    # Ürün uyumu (40)
    if len(fit_keywords) >= 2:
        score.add(40, "web sitesi ürünlerinizle uyumlu (" + ", ".join(fit_keywords[:4]) + ")")
    elif len(fit_keywords) == 1:
        score.add(25, f"web sitesinde '{fit_keywords[0]}' geçiyor")
    else:
        matched = name_matches(name, site_words)
        if matched:
            score.add(20, f"firma adında '{matched[0]}' geçiyor")
        elif from_group_search:
            score.add(10, "ürün grubuna özel aramadan geldi")

    # Ulaşılabilirlik (25)
    if has_mobile:
        score.add(15, "cep telefonu var (WhatsApp)")
    elif has_landline:
        score.add(5, "sabit hat var")
    if has_instagram:
        score.add(10, "Instagram hesabı var")

    # Aktif işletme (20)
    if activity >= 3:
        score.add(20, "çok yorum almış, aktif işletme")
    elif activity == 2:
        score.add(12, "yorumları var, aktif görünüyor")
    elif activity == 1:
        score.add(5, "az yorumu var")

    # İşletme tipi (15)
    if business_type in RETAIL_TYPES:
        score.add(15, "perakende/butik")
    elif business_type in WHOLESALE_TYPES:
        score.add(8, "toptancı/distribütör")
    else:
        score.add(5, "işletme tipi bilinmiyor")

    score.total = min(score.total, 100)
    return score


def score_place(place, group=None, business_type: str = "UNKNOWN") -> Score:
    """Google arama sonucu için (web sitesi henüz taranmadan) ön puan."""
    return compute(
        name=place.name,
        site_words=group.site_keyword_list() if group else [],
        fit_keywords=[],
        has_mobile=place.is_mobile,
        has_landline=bool(place.phone) and not place.is_mobile,
        has_instagram=False,
        activity=activity_level(place.rating_count),
        business_type=business_type,
        from_group_search=group is not None,
        closed=place.is_closed_permanently,
    )


def score_lead(lead) -> Score:
    """Kayıtlı aday için puan. Lead.save() içinde çağrılır."""
    group = lead.product_group
    fits = [w.strip() for w in (lead.fit_keywords or "").split(",") if w.strip()]
    own_mobile = phone.is_mobile(lead.phone)
    return compute(
        name=lead.name,
        site_words=group.site_keyword_list() if group else [],
        fit_keywords=fits,
        has_mobile=own_mobile or lead.google_mobile,
        has_landline=bool(lead.phone) and not own_mobile,
        has_instagram=bool(lead.instagram_username),
        activity=lead.activity_level,
        business_type=lead.business_type,
        from_group_search=bool(group and lead.search_keyword),
    )
