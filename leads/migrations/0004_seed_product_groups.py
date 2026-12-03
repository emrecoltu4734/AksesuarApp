"""Başlangıç ürün grupları ve şablonlar. Hepsi yönetim panelinden düzenlenebilir."""

from django.db import migrations

SUMMER = {
    "name": "Yaz şapkası (hasır, vizör)",
    "season": "SUMMER",
    "contact_months": "12,1,2,3,4",
    "sort_order": 1,
    "selling_points": (
        "Modellerimiz Trendyol mağazamızda yüksek puan ve çok sayıda müşteri yorumu almış, "
        "satışı kanıtlanmış ürünlerden oluşuyor."
    ),
    "search_keywords": "\n".join([
        "mayo mağazası", "plaj giyim mağazası", "tesettür mayo mağazası", "haşema mağazası",
        "hediyelik eşya", "butik", "şapka mağazası", "otel butik",
    ]),
    "target_locations": "\n".join([
        "Antalya / Kaş", "Antalya / Kemer", "Antalya / Side", "Antalya / Alanya",
        "Muğla / Bodrum", "Muğla / Fethiye", "Muğla / Marmaris", "İzmir / Çeşme",
        "Aydın / Kuşadası", "Aydın / Didim", "Balıkesir / Ayvalık", "Çanakkale / Bozcaada",
    ]),
    "instagram_hashtags": "\n".join([
        "hasırşapka", "plajşapkası", "plajmodası", "mayobutik", "haşema", "tesettürmayo", "tatilbutik",
    ]),
    "site_keywords": "mayo, bikini, haşema, plaj, şapka, hasır, pareo, tatil, güneş",
}

WINTER = {
    "name": "Kış ürünleri (bere, şal) - örnek, düzenleyin",
    "season": "WINTER",
    "contact_months": "7,8,9,10",
    "sort_order": 2,
    "selling_points": "",
    "search_keywords": "\n".join([
        "tesettür butik", "kadın giyim mağazası", "çocuk giyim mağazası", "spor mağazası",
        "hediyelik eşya", "butik",
    ]),
    "target_locations": "\n".join([
        "Erzurum", "Kars", "Sivas", "Kayseri", "Ankara", "Bursa", "Bolu", "Konya",
    ]),
    "instagram_hashtags": "\n".join(["beremodelleri", "tesettürbutik", "şalmodelleri", "kışmodası"]),
    "site_keywords": "bere, atkı, şal, eşarp, tesettür, kaban, mont, kışlık, eldiven",
}

GROUP_TEMPLATES = {
    SUMMER["name"]: [
        (
            "Yaz şapkası - ilk mesaj",
            "WHATSAPP",
            "Merhaba, {firma} ekibine iyi günler. {marka} olarak güneş koruyucu hasır ve vizör "
            "şapkalarımızı mağazalara toptan sunuyoruz. {urun_ozet}\n\n"
            "Yaz sezonu için şimdiden sipariş planlıyorsanız fiyat listesi ve minimum sipariş "
            "bilgisini paylaşabiliriz. Katalog: {katalog}\n\n"
            "İlgilenmezseniz yazmanız yeterli, tekrar rahatsız etmeyiz.",
        ),
        (
            "Yaz şapkası - ilk mesaj",
            "INSTAGRAM",
            "Merhaba, {firma} sayfanızı inceledik, ürünleriniz çok güzel. {marka} olarak hasır ve "
            "vizör şapkalarımızı mağazalara toptan sunuyoruz; plaj ürünlerinizin yanında iyi "
            "gidebileceğini düşündük. Katalog: {katalog}\n"
            "İlgilenmezseniz sorun değil, tekrar yazmayız.",
        ),
    ],
    WINTER["name"]: [
        (
            "Kış ürünleri - ilk mesaj",
            "WHATSAPP",
            "Merhaba, {firma} ekibine iyi günler. {marka} olarak kış sezonu için bere ve şal "
            "ürünlerimizi mağazalara toptan sunuyoruz. {urun_ozet}\n\nKatalog: {katalog}\n\n"
            "İlgilenmezseniz yazmanız yeterli, tekrar rahatsız etmeyiz.",
        ),
    ],
}

# 0002'deki genel şablonların ilk hali. Kullanıcı değiştirmediyse marka ile güncellenir.
OLD_GENERIC = {
    ("İlk mesaj", "WHATSAPP"): (
        "Merhaba, {firma} ekibine iyi günler. Şal, eşarp, bere, şapka ve çanta "
        "ürünlerimizi toptan olarak sunuyoruz. Ürünlerinizle uyumlu olabileceğini "
        "düşündük. Kataloğumuzu buradan inceleyebilirsiniz: {katalog}\n\n"
        "İlgilenmezseniz yazmanız yeterli, tekrar rahatsız etmeyiz."
    ),
    ("İlk mesaj", "INSTAGRAM"): (
        "Merhaba, {firma} sayfanızı inceledik, ürünleriniz çok güzel. Şal, eşarp, bere, "
        "şapka ve çanta ürünlerimizi toptan sunuyoruz. Kataloğumuz: {katalog}\n"
        "İlgilenmezseniz sorun değil, tekrar yazmayız."
    ),
}
NEW_GENERIC = {
    ("İlk mesaj", "WHATSAPP"): (
        "Merhaba, {firma} ekibine iyi günler. {marka} olarak aksesuar ürünlerimizi mağazalara "
        "toptan sunuyoruz. {urun_ozet}\n\nKataloğumuzu buradan inceleyebilirsiniz: {katalog}\n\n"
        "İlgilenmezseniz yazmanız yeterli, tekrar rahatsız etmeyiz."
    ),
    ("İlk mesaj", "INSTAGRAM"): (
        "Merhaba, {firma} sayfanızı inceledik, ürünleriniz çok güzel. {marka} olarak aksesuar "
        "ürünlerimizi mağazalara toptan sunuyoruz. Kataloğumuz: {katalog}\n"
        "İlgilenmezseniz sorun değil, tekrar yazmayız."
    ),
}


def seed(apps, schema_editor):
    ProductGroup = apps.get_model("leads", "ProductGroup")
    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for data in (SUMMER, WINTER):
        group, _ = ProductGroup.objects.get_or_create(name=data["name"], defaults=data)
        for name, channel, body in GROUP_TEMPLATES[data["name"]]:
            MessageTemplate.objects.get_or_create(
                name=name, channel=channel, product_group=group,
                defaults={"body": body, "is_default": True},
            )
    for key, old_body in OLD_GENERIC.items():
        MessageTemplate.objects.filter(
            name=key[0], channel=key[1], product_group__isnull=True, body=old_body
        ).update(body=NEW_GENERIC[key])


def unseed(apps, schema_editor):
    ProductGroup = apps.get_model("leads", "ProductGroup")
    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for key, new_body in NEW_GENERIC.items():
        MessageTemplate.objects.filter(
            name=key[0], channel=key[1], product_group__isnull=True, body=new_body
        ).update(body=OLD_GENERIC[key])
    ProductGroup.objects.filter(name__in=[SUMMER["name"], WINTER["name"]]).delete()


class Migration(migrations.Migration):
    dependencies = [("leads", "0003_product_groups")]
    operations = [migrations.RunPython(seed, unseed)]
