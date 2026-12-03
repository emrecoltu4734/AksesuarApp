"""Mevcut adayların öncelik puanını hesaplar ve katalog gönderim şablonlarını ekler."""

from django.db import migrations

CATALOG_TEMPLATES = [
    (
        "Katalog gönderimi",
        "WHATSAPP",
        "İlginiz için teşekkürler. Kataloğumuzu buradan inceleyebilirsiniz: {katalog}\n\n"
        "Beğendiğiniz modellerin kodlarını yazarsanız fiyat ve minimum sipariş bilgisini "
        "hemen iletelim.",
    ),
    (
        "Katalog gönderimi",
        "INSTAGRAM",
        "İlginiz için teşekkürler. Kataloğumuz: {katalog}\n"
        "Beğendiğiniz modelleri yazarsanız fiyat ve minimum sipariş bilgisini iletelim.",
    ),
]


def forwards(apps, schema_editor):
    from leads.services import phone, scoring

    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for name, channel, body in CATALOG_TEMPLATES:
        MessageTemplate.objects.get_or_create(
            name=name, channel=channel, product_group=None, defaults={"body": body}
        )

    Lead = apps.get_model("leads", "Lead")
    for lead in Lead.objects.select_related("product_group"):
        group = lead.product_group
        words = []
        if group:
            words = [w.strip() for w in (group.site_keywords or "").replace(",", "\n").splitlines() if w.strip()]
        fits = [w.strip() for w in (lead.fit_keywords or "").split(",") if w.strip()]
        mobile = phone.is_mobile(lead.phone)
        score = scoring.compute(
            name=lead.name,
            site_words=words,
            fit_keywords=fits,
            has_mobile=mobile,
            has_landline=bool(lead.phone) and not mobile,
            has_instagram=bool(lead.instagram_username),
            activity=0,
            business_type=lead.business_type,
            from_group_search=bool(group and lead.search_keyword),
        )
        Lead.objects.filter(pk=lead.pk).update(priority_score=score.total)


def backwards(apps, schema_editor):
    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for name, channel, _ in CATALOG_TEMPLATES:
        MessageTemplate.objects.filter(name=name, channel=channel, product_group=None).delete()


class Migration(migrations.Migration):
    dependencies = [("leads", "0005_priority_and_catalog")]
    operations = [migrations.RunPython(forwards, backwards)]
