from django.contrib import admin

from .models import (
    ChecklistItem,
    ChecklistSession,
    ChecklistSessionItem,
    ForgottenReport,
    Location,
    ScheduledActivity,
)


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "created_at")
    search_fields = ("name",)


@admin.register(ChecklistItem)
class ChecklistItemAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "created_at")
    list_filter = ("location",)
    search_fields = ("name",)


class ChecklistSessionItemInline(admin.TabularInline):
    model = ChecklistSessionItem
    extra = 0
    readonly_fields = ("item", "item_name", "is_checked")


@admin.register(ChecklistSession)
class ChecklistSessionAdmin(admin.ModelAdmin):
    list_display = ("user", "location", "checked_items", "total_items", "is_completed", "created_at")
    list_filter = ("is_completed", "location")
    date_hierarchy = "created_at"
    inlines = [ChecklistSessionItemInline]


@admin.register(ForgottenReport)
class ForgottenReportAdmin(admin.ModelAdmin):
    list_display = ("user", "location", "display_name", "forgotten_date", "created_at")
    list_filter = ("location", "forgotten_date")
    search_fields = ("custom_item_name", "item__name", "reason_or_note")
    date_hierarchy = "forgotten_date"


@admin.register(ScheduledActivity)
class ScheduledActivityAdmin(admin.ModelAdmin):
    list_display = ("user", "display_title", "location", "start_at", "is_checked")
    list_filter = ("location",)
    date_hierarchy = "start_at"
