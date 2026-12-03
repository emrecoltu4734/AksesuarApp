"""Aday (firma) takibi için veri modeli.

Google Places verisi hakkında not: Google'ın kuralları Place ID dışındaki
içeriğin kalıcı saklanmasını kısıtlar. Bu yüzden Google'dan gelen telefon,
adres, web sitesi gibi bilgiler kaydedilmez; ekranda gerektiğinde canlı
çekilir. Kaydedilen alanlar: Place ID, sizin verdiğiniz etiket/isim, sizin
notlarınız ve firmanın kendi web sitesinden bulunan Instagram adı. Telefonu
siz doğrularsanız (örn. görüştükten sonra) `phone` alanına kendiniz yazarsınız.
"""

import re

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .services import instagram, phone, scoring


class BusinessType(models.TextChoices):
    UNKNOWN = "UNKNOWN", "Bilinmiyor"
    WHOLESALER = "WHOLESALER", "Toptancı"
    RETAILER = "RETAILER", "Mağaza"
    BOUTIQUE = "BOUTIQUE", "Butik"
    DISTRIBUTOR = "DISTRIBUTOR", "Distribütör"
    ONLINE = "ONLINE", "Online satıcı"


class Source(models.TextChoices):
    GOOGLE = "GOOGLE", "Google"
    INSTAGRAM = "INSTAGRAM", "Instagram (elle)"
    MANUAL = "MANUAL", "Elle eklendi"


class Status(models.TextChoices):
    NEW = "NEW", "Yeni"
    CONTACTED = "CONTACTED", "Mesaj atıldı"
    REPLIED = "REPLIED", "Yanıt verdi"
    CATALOG_SENT = "CATALOG_SENT", "Katalog gönderildi"
    ORDER = "ORDER", "Sipariş"
    NOT_INTERESTED = "NOT_INTERESTED", "İlgilenmiyor"


# Takip listesinde artık gösterilmeyecek "kapalı" durumlar.
CLOSED_STATUSES = (Status.ORDER, Status.NOT_INTERESTED)


class Channel(models.TextChoices):
    WHATSAPP = "WHATSAPP", "WhatsApp"
    INSTAGRAM = "INSTAGRAM", "Instagram"
    PHONE = "PHONE", "Telefon"
    VISIT = "VISIT", "Ziyaret"
    EMAIL = "EMAIL", "E-posta"
    OTHER = "OTHER", "Diğer"


class Season(models.TextChoices):
    SUMMER = "SUMMER", "Yaz"
    WINTER = "WINTER", "Kış"
    ALL_YEAR = "ALL_YEAR", "Tüm yıl"


MONTH_NAMES = [
    "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
]


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


class ProductGroup(models.Model):
    """Satılan ürün grubu ve onu satabilecek müşterileri bulma bilgileri."""

    name = models.CharField("Ad", max_length=100)
    season = models.CharField("Sezon", max_length=10, choices=Season.choices, default=Season.ALL_YEAR)
    contact_months = models.CharField(
        "Mağazalara ulaşma ayları",
        max_length=40,
        blank=True,
        help_text="Ay numaraları, virgülle. Örn yaz ürünü için: 12,1,2,3,4",
    )
    catalog_url = models.URLField(
        "Katalog linki",
        blank=True,
        help_text="Bu ürün grubunun kataloğu (ör. Google Drive PDF linki). Boşsa .env'deki CATALOG_URL kullanılır.",
    )
    selling_points = models.TextField(
        "Mesajda öne çıkacak cümle",
        blank=True,
        help_text="Mesaj şablonlarındaki {urun_ozet} yerine yazılır.",
    )
    search_keywords = models.TextField(
        "Google arama kelimeleri", blank=True, help_text="Her satıra bir kelime. Örn: mayo mağazası"
    )
    target_locations = models.TextField(
        "Hedef bölgeler",
        blank=True,
        help_text="Her satıra 'İl' ya da 'İl / İlçe'. Örn: Muğla / Bodrum",
    )
    instagram_hashtags = models.TextField(
        "Instagram hashtag'leri", blank=True, help_text="Her satıra bir hashtag, # olmadan."
    )
    site_keywords = models.TextField(
        "Uyum kelimeleri",
        blank=True,
        help_text="Firmanın web sitesinde geçerse uyumlu sayılır. Virgül veya satırla ayırın.",
    )
    is_active = models.BooleanField("Aktif", default=True)
    sort_order = models.PositiveIntegerField("Sıra", default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name = "Ürün grubu"
        verbose_name_plural = "Ürün grupları"

    def __str__(self) -> str:
        return self.name

    def keyword_list(self) -> list[str]:
        return _lines(self.search_keywords)

    def hashtag_list(self) -> list[str]:
        return [h.lstrip("#").replace(" ", "") for h in _lines(self.instagram_hashtags)]

    def site_keyword_list(self) -> list[str]:
        raw = (self.site_keywords or "").replace(",", "\n")
        return _lines(raw)

    def location_list(self) -> list[dict]:
        """[{'city': 'Muğla', 'district': 'Bodrum', 'label': 'Bodrum (Muğla)'}]"""
        out = []
        for line in _lines(self.target_locations):
            city, _, district = (part.strip() for part in line.partition("/"))
            label = f"{district} ({city})" if district else city
            out.append({"city": city, "district": district, "label": label})
        return out

    def month_numbers(self) -> list[int]:
        nums = []
        for part in (self.contact_months or "").split(","):
            part = part.strip()
            if part.isdigit() and 1 <= int(part) <= 12:
                nums.append(int(part))
        return nums

    def contact_months_display(self) -> str:
        return ", ".join(MONTH_NAMES[m] for m in self.month_numbers())

    def is_contact_time(self, month: int | None = None) -> bool:
        month = month or timezone.localdate().month
        return month in self.month_numbers()


class Lead(models.Model):
    name = models.CharField("Firma adı", max_length=200)
    city = models.CharField("Şehir", max_length=50, blank=True)
    business_type = models.CharField(
        "İşletme tipi", max_length=20, choices=BusinessType.choices, default=BusinessType.UNKNOWN
    )
    categories = models.CharField(
        "Ürün kategorileri", max_length=200, blank=True, help_text="Örn: şal, eşarp, çanta"
    )

    product_group = models.ForeignKey(
        ProductGroup,
        verbose_name="Ürün grubu",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="leads",
    )
    fit_keywords = models.CharField(
        "Web sitesinde bulunan uyum kelimeleri", max_length=300, blank=True, default=""
    )
    # Google verisinden türetilen sinyaller (ham veri değil): puanlama için.
    activity_level = models.PositiveSmallIntegerField(
        "Aktiflik seviyesi", default=0, help_text="0-3: Google'daki yorum sayısı seviyesi"
    )
    google_mobile = models.BooleanField("Google'da cep numarası var", default=False)
    priority_score = models.PositiveSmallIntegerField("Öncelik puanı", default=0, db_index=True)

    source = models.CharField("Kaynak", max_length=20, choices=Source.choices)
    search_keyword = models.CharField("Bulunduğu arama", max_length=200, blank=True)
    google_place_id = models.CharField(max_length=300, blank=True, default="")

    instagram_username = models.CharField("Instagram", max_length=30, blank=True, default="")
    phone = models.CharField(
        "Telefon (doğrulanmış)",
        max_length=12,
        blank=True,
        default="",
        help_text="Kendi doğruladığınız numara. 90 ile başlayan 12 hane olarak saklanır.",
    )

    status = models.CharField("Durum", max_length=20, choices=Status.choices, default=Status.NEW)
    next_follow_up = models.DateField("Takip tarihi", null=True, blank=True)
    do_not_contact = models.BooleanField(
        "Bir daha yazma", default=False, help_text="Ret/opt-out: bu firmaya tekrar mesaj atılmaz."
    )
    notes = models.TextField("Notlar", blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Aday"
        verbose_name_plural = "Adaylar"
        constraints = [
            models.UniqueConstraint(
                fields=["google_place_id"],
                condition=~Q(google_place_id=""),
                name="uniq_lead_google_place_id",
            ),
            models.UniqueConstraint(
                fields=["instagram_username"],
                condition=~Q(instagram_username=""),
                name="uniq_lead_instagram_username",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.instagram_username = instagram.normalize_username(self.instagram_username)
        self.phone = phone.normalize_tr_phone(self.phone)
        self.priority_score = scoring.score_lead(self).total
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"priority_score"}
        super().save(*args, **kwargs)

    @property
    def priority(self) -> scoring.Score:
        return scoring.score_lead(self)

    @property
    def priority_level(self) -> str:
        return scoring.level_for(self.priority_score)

    @property
    def catalog_url(self) -> str:
        if self.product_group and self.product_group.catalog_url:
            return self.product_group.catalog_url
        return settings.CATALOG_URL

    # --- Görünüm yardımcıları ---

    @property
    def is_closed(self) -> bool:
        return self.status in CLOSED_STATUSES

    @property
    def can_contact(self) -> bool:
        return not self.do_not_contact

    @property
    def instagram_profile_url(self) -> str:
        return instagram.profile_url(self.instagram_username)

    @property
    def instagram_dm_url(self) -> str:
        return instagram.dm_url(self.instagram_username)

    @property
    def phone_display(self) -> str:
        return phone.format_display(self.phone)

    @property
    def is_follow_up_due(self) -> bool:
        return bool(self.next_follow_up and self.next_follow_up <= timezone.localdate())


class ContactLog(models.Model):
    """Her temas (mesaj, arama, ziyaret) için bir kayıt."""

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="contacts")
    channel = models.CharField("Kanal", max_length=20, choices=Channel.choices)
    note = models.TextField("Not", blank=True)
    status_after = models.CharField(
        "Sonraki durum", max_length=20, choices=Status.choices, blank=True
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Temas"
        verbose_name_plural = "Temaslar"

    def __str__(self) -> str:
        return f"{self.lead} - {self.get_channel_display()}"


class MessageTemplate(models.Model):
    """Hazır mesaj.

    Yer tutucular: {firma}, {katalog}, {marka}, {urun} (ürün grubu adı),
    {urun_ozet} (ürün grubunun öne çıkan cümlesi).
    """

    name = models.CharField("Ad", max_length=100)
    channel = models.CharField("Kanal", max_length=20, choices=Channel.choices)
    product_group = models.ForeignKey(
        ProductGroup,
        verbose_name="Ürün grubu",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="templates",
        help_text="Boşsa tüm adaylarda görünür.",
    )
    body = models.TextField("Metin")
    is_default = models.BooleanField("Bu kanal için varsayılan", default=False)

    class Meta:
        ordering = ["channel", "product_group", "-is_default", "name"]
        verbose_name = "Mesaj şablonu"
        verbose_name_plural = "Mesaj şablonları"

    def __str__(self) -> str:
        return f"{self.get_channel_display()}: {self.name}"

    def render(self, lead: Lead | None = None, firma: str = "") -> str:
        group = self.product_group or (lead.product_group if lead else None)
        values = {
            "{firma}": firma or (lead.name if lead else ""),
            "{katalog}": (group.catalog_url if group and group.catalog_url else settings.CATALOG_URL)
            or "(katalog linki)",
            "{marka}": settings.BRAND_NAME or "(marka adı)",
            "{urun}": group.name if group else "ürünlerimiz",
            "{urun_ozet}": group.selling_points if group and group.selling_points else "",
        }
        # str.format yerine replace: metindeki diğer süslü parantezler bozulmaz.
        text = self.body
        for key, value in values.items():
            text = text.replace(key, value)
        # Boş kalan yer tutucuların bıraktığı fazla boşlukları temizle.
        lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.split("\n")]
        return "\n".join(lines).strip()


class ApiUsage(models.Model):
    """Google API çağrı sayacı (ay bazında). Bütçe tavanı için."""

    month = models.CharField(max_length=7)  # 'YYYY-MM'
    kind = models.CharField(max_length=30)  # 'text_search', 'place_details'
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["month", "kind"], name="uniq_api_usage_month_kind")
        ]
        verbose_name = "API kullanımı"
        verbose_name_plural = "API kullanımı"

    def __str__(self) -> str:
        return f"{self.month} {self.kind}: {self.count}"
