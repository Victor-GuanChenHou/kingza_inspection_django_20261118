"""Back office (/admin/).

Day-to-day data entry happens on the main web page, which writes the audit
trail. The admin is mainly for IT: user accounts, and read-only views of the
data, the audit trail and the reminder log.
"""
from django.contrib import admin

from .models import AuditLog, Item, MailLog, Report, ReportFile


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Item)
class ItemAdmin(ReadOnlyAdmin):
    list_display = ("code", "name", "supplier", "material", "category", "archived", "updated_at")
    list_filter = ("archived", "material", "category")
    search_fields = ("code", "name", "supplier", "supplier_code")


@admin.register(Report)
class ReportAdmin(ReadOnlyAdmin):
    list_display = ("item", "report_type", "title", "test_date", "expiry_date", "updated_by")
    list_filter = ("report_type",)
    search_fields = ("item__name", "item__code", "title", "lab")
    date_hierarchy = "expiry_date"


@admin.register(ReportFile)
class ReportFileAdmin(ReadOnlyAdmin):
    list_display = ("filename", "report", "mime", "size", "uploaded_by", "uploaded_at")
    search_fields = ("filename", "sha256")


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("at", "user_name", "action", "item_name", "detail")
    list_filter = ("action", "user_name")
    search_fields = ("item_name", "detail", "user_name")
    date_hierarchy = "at"


@admin.register(MailLog)
class MailLogAdmin(ReadOnlyAdmin):
    list_display = ("sent_at", "trigger", "count", "result")
