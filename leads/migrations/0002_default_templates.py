from django.db import migrations

TEMPLATES = [
    (
        "İlk mesaj",
        "WHATSAPP",
        "Merhaba, {firma} ekibine iyi günler. Şal, eşarp, bere, şapka ve çanta "
        "ürünlerimizi toptan olarak sunuyoruz. Ürünlerinizle uyumlu olabileceğini "
        "düşündük. Kataloğumuzu buradan inceleyebilirsiniz: {katalog}\n\n"
        "İlgilenmezseniz yazmanız yeterli, tekrar rahatsız etmeyiz.",
        True,
    ),
    (
        "Takip mesajı",
        "WHATSAPP",
        "Merhaba, geçen hafta kataloğumuzu paylaşmıştık. Sezon ürünlerimiz için "
        "fiyat ve minimum sipariş bilgisi isterseniz yardımcı olmaktan memnuniyet duyarız.",
        False,
    ),
    (
        "İlk mesaj",
        "INSTAGRAM",
        "Merhaba, {firma} sayfanızı inceledik, ürünleriniz çok güzel. Şal, eşarp, bere, "
        "şapka ve çanta ürünlerimizi toptan sunuyoruz. Kataloğumuz: {katalog}\n"
        "İlgilenmezseniz sorun değil, tekrar yazmayız.",
        True,
    ),
]


def add_templates(apps, schema_editor):
    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for name, channel, body, is_default in TEMPLATES:
        MessageTemplate.objects.get_or_create(
            name=name, channel=channel, defaults={"body": body, "is_default": is_default}
        )


def remove_templates(apps, schema_editor):
    MessageTemplate = apps.get_model("leads", "MessageTemplate")
    for name, channel, _body, _d in TEMPLATES:
        MessageTemplate.objects.filter(name=name, channel=channel).delete()


class Migration(migrations.Migration):
    dependencies = [("leads", "0001_initial")]
    operations = [migrations.RunPython(add_templates, remove_templates)]
