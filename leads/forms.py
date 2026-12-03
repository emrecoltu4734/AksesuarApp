from django import forms

from .cities import CITIES
from .models import BusinessType, Channel, ContactLog, Lead, ProductGroup, Status
from .services import instagram

CITY_CHOICES = [("", "Şehir seçin")] + [(c, c) for c in CITIES]


def product_group_field(label="Ürün grubu", required=False):
    return forms.ModelChoiceField(
        label=label,
        queryset=ProductGroup.objects.filter(is_active=True),
        required=required,
        empty_label="Seçilmedi",
    )


class SearchForm(forms.Form):
    keyword = forms.CharField(
        label="Ne arıyorsunuz?",
        max_length=100,
        widget=forms.TextInput(attrs={"list": "keyword-suggestions", "placeholder": "örn. şal toptancısı"}),
    )
    city = forms.ChoiceField(label="Şehir", choices=CITY_CHOICES)
    district = forms.CharField(
        label="İlçe / semt (isteğe bağlı)",
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "örn. Merter"}),
    )
    grup = product_group_field()

    def query(self) -> str:
        d = self.cleaned_data
        parts = [d["keyword"].strip(), d.get("district", "").strip(), d["city"]]
        return " ".join(p for p in parts if p)


class SaveFromGoogleForm(forms.Form):
    place_id = forms.CharField(max_length=300)
    name = forms.CharField(max_length=200)
    city = forms.CharField(max_length=50, required=False)
    keyword = forms.CharField(max_length=200, required=False)
    website = forms.CharField(max_length=500, required=False)
    business_type = forms.ChoiceField(choices=BusinessType.choices, required=False)
    product_group = forms.ModelChoiceField(queryset=ProductGroup.objects.all(), required=False)
    activity_level = forms.IntegerField(min_value=0, max_value=3, required=False)
    google_mobile = forms.BooleanField(required=False)


class InstagramBulkAddForm(forms.Form):
    usernames = forms.CharField(
        label="Instagram kullanıcı adları veya profil linkleri",
        help_text="Her satıra bir hesap. Örn: @butikayse veya https://instagram.com/butikayse",
        widget=forms.Textarea(attrs={"rows": 8}),
    )
    city = forms.ChoiceField(label="Şehir (isteğe bağlı)", choices=CITY_CHOICES, required=False)
    business_type = forms.ChoiceField(
        label="İşletme tipi", choices=BusinessType.choices, initial=BusinessType.UNKNOWN
    )
    categories = forms.CharField(label="Ürün kategorileri", max_length=200, required=False)
    product_group = product_group_field()

    def parsed(self) -> tuple[list[str], list[str]]:
        """(geçerli kullanıcı adları, geçersiz satırlar)"""
        valid, invalid = [], []
        for line in self.cleaned_data["usernames"].splitlines():
            line = line.strip()
            if not line:
                continue
            user = instagram.normalize_username(line)
            if user:
                if user not in valid:
                    valid.append(user)
            else:
                invalid.append(line)
        return valid, invalid


class LeadForm(forms.ModelForm):
    class Meta:
        model = Lead
        fields = [
            "name", "city", "business_type", "product_group", "categories", "instagram_username",
            "phone", "status", "next_follow_up", "do_not_contact", "notes",
        ]
        widgets = {
            "city": forms.Select(choices=CITY_CHOICES),
            "next_follow_up": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.phone and not self.is_bound:
            self.initial["phone"] = self.instance.phone_display

    def clean_instagram_username(self):
        raw = self.cleaned_data.get("instagram_username", "")
        if not raw:
            return ""
        user = instagram.normalize_username(raw)
        if not user:
            raise forms.ValidationError("Geçerli bir Instagram kullanıcı adı girin.")
        clash = Lead.objects.filter(instagram_username=user).exclude(pk=self.instance.pk).first()
        if clash:
            raise forms.ValidationError(f"Bu hesap zaten kayıtlı: {clash.name}")
        return user

    def clean_phone(self):
        from .services.phone import normalize_tr_phone

        raw = self.cleaned_data.get("phone", "")
        if not raw:
            return ""
        num = normalize_tr_phone(raw)
        if not num:
            raise forms.ValidationError("Numarayı 0532 123 45 67 biçiminde yazın.")
        return num


class ContactLogForm(forms.ModelForm):
    follow_up_days = forms.IntegerField(
        label="Kaç gün sonra takip?", min_value=0, max_value=365, required=False
    )

    class Meta:
        model = ContactLog
        fields = ["channel", "status_after", "note"]
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status_after"].required = False
        self.fields["status_after"].choices = [("", "Durumu değiştirme")] + list(Status.choices)
        self.fields["channel"].initial = Channel.WHATSAPP


class ManualLeadForm(forms.Form):
    """Google Haritalar'da tarayıcıdan, fuarda veya başka yerde bulunan firma."""

    name = forms.CharField(label="Firma adı", max_length=200)
    city = forms.ChoiceField(label="Şehir", choices=CITY_CHOICES, required=False)
    business_type = forms.ChoiceField(
        label="İşletme tipi", choices=BusinessType.choices, initial=BusinessType.UNKNOWN
    )
    product_group = product_group_field()
    phone = forms.CharField(label="Telefon", max_length=30, required=False)
    instagram_username = forms.CharField(label="Instagram", max_length=100, required=False)
    website = forms.CharField(
        label="Web sitesi",
        max_length=500,
        required=False,
        help_text="Yazarsanız sitede Instagram hesabı ve uyum kelimeleri aranır.",
    )
    notes = forms.CharField(label="Not", widget=forms.Textarea(attrs={"rows": 2}), required=False)

    def clean_phone(self):
        from .services.phone import normalize_tr_phone

        raw = self.cleaned_data.get("phone", "")
        if not raw:
            return ""
        num = normalize_tr_phone(raw)
        if not num:
            raise forms.ValidationError("Numarayı 0532 123 45 67 biçiminde yazın.")
        return num

    def clean_instagram_username(self):
        raw = self.cleaned_data.get("instagram_username", "")
        if not raw:
            return ""
        user = instagram.normalize_username(raw)
        if not user:
            raise forms.ValidationError("Geçerli bir Instagram kullanıcı adı girin.")
        return user
