from django.contrib import admin

from .models import ApiUsage, ContactLog, Lead, MessageTemplate, ProductGroup


class ContactLogInline(admin.TabularInline):
    model = ContactLog
    extra = 0


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "business_type", "product_group", "priority_score", "status", "instagram_username", "next_follow_up", "do_not_contact")
    list_filter = ("status", "product_group", "source", "business_type", "do_not_contact", "city")
    search_fields = ("name", "instagram_username", "notes", "categories")
    inlines = [ContactLogInline]


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "channel", "product_group", "is_default")
    list_filter = ("channel", "product_group")
    fields = ("name", "channel", "product_group", "is_default", "body")

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["body"].help_text = (
            "Kullanabileceğiniz yer tutucular: {firma} firma adı, {marka} mağaza adınız, "
            "{katalog} katalog linki, {urun} ürün grubu adı, {urun_ozet} ürün grubunun öne çıkan cümlesi."
        )
        return form


@admin.register(ProductGroup)
class ProductGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "season", "contact_months", "is_active", "sort_order")
    list_editable = ("is_active", "sort_order")
    fieldsets = (
        (None, {"fields": ("name", "season", "contact_months", "is_active", "sort_order")}),
        ("Katalog ve mesaj", {"fields": ("catalog_url", "selling_points")}),
        ("Müşteri bulma", {"fields": ("search_keywords", "target_locations", "instagram_hashtags", "site_keywords")}),
    )


@admin.register(ApiUsage)
class ApiUsageAdmin(admin.ModelAdmin):
    list_display = ("month", "kind", "count")
