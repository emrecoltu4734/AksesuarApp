from django.contrib import admin

from .models import ApiUsage, ContactLog, Lead, MessageTemplate


class ContactLogInline(admin.TabularInline):
    model = ContactLog
    extra = 0


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "business_type", "status", "instagram_username", "next_follow_up", "do_not_contact")
    list_filter = ("status", "source", "business_type", "do_not_contact", "city")
    search_fields = ("name", "instagram_username", "notes", "categories")
    inlines = [ContactLogInline]


@admin.register(MessageTemplate)
class MessageTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "channel", "is_default")
    list_filter = ("channel",)


@admin.register(ApiUsage)
class ApiUsageAdmin(admin.ModelAdmin):
    list_display = ("month", "kind", "count")
