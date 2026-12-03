"""Aday (firma) takibi için veri modeli.

Google Places verisi hakkında not: Google'ın kuralları Place ID dışındaki
içeriğin kalıcı saklanmasını kısıtlar. Bu yüzden Google'dan gelen telefon,
adres, web sitesi gibi bilgiler kaydedilmez; ekranda gerektiğinde canlı
çekilir. Kaydedilen alanlar: Place ID, sizin verdiğiniz etiket/isim, sizin
notlarınız ve firmanın kendi web sitesinden bulunan Instagram adı. Telefonu
siz doğrularsanız (örn. görüştükten sonra) `phone` alanına kendiniz yazarsınız.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .services import instagram, phone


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


class Lead(models.Model):
    name = models.CharField("Firma adı", max_length=200)
    city = models.CharField("Şehir", max_length=50, blank=True)
    business_type = models.CharField(
        "İşletme tipi", max_length=20, choices=BusinessType.choices, default=BusinessType.UNKNOWN
    )
    categories = models.CharField(
        "Ürün kategorileri", max_length=200, blank=True, help_text="Örn: şal, eşarp, çanta"
    )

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
        super().save(*args, **kwargs)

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
    """Hazır mesaj. {firma} ve {katalog} yer tutucuları desteklenir."""

    name = models.CharField("Ad", max_length=100)
    channel = models.CharField("Kanal", max_length=20, choices=Channel.choices)
    body = models.TextField("Metin")
    is_default = models.BooleanField("Bu kanal için varsayılan", default=False)

    class Meta:
        ordering = ["channel", "-is_default", "name"]
        verbose_name = "Mesaj şablonu"
        verbose_name_plural = "Mesaj şablonları"

    def __str__(self) -> str:
        return f"{self.get_channel_display()}: {self.name}"

    def render(self, lead: Lead | None = None, firma: str = "") -> str:
        firma_adi = firma or (lead.name if lead else "")
        katalog = settings.CATALOG_URL or "(katalog linki)"
        # str.format yerine replace: metindeki diğer süslü parantezler bozulmaz.
        return self.body.replace("{firma}", firma_adi).replace("{katalog}", katalog)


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
