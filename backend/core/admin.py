import csv

from django.contrib import admin, messages
from django.http import HttpResponse

from core.audit import audit
from core.models import AuditLog, ContactMessage, Notification, Report, SiteSettings
from core.permissions import has_perm
from core.staff_site import staff_site


@admin.register(SiteSettings, site=staff_site)
class SiteSettingsAdmin(admin.ModelAdmin):
    readonly_fields = ("min_photos_to_publish", "max_photos")
    fieldsets = (
        ("Agency", {"fields": ("agency_name", "tagline", "photography_partner", ("support_email", "support_phone", "whatsapp_number"), "office_city", "hero_image", "hero_image_alt")}),
        ("Directory & privacy policies", {"fields": ("display_name_mode", "price_visibility", "agency_markup_percent", "appearance_filter_enabled")}),
        ("Model onboarding", {"fields": ("min_model_age", ("min_photos_to_publish", "max_photos", "max_photo_mb"))}),
        ("Featured policy", {"fields": ("featured_default_validity_days", "featured_policy_text")}),
        ("Messages", {"fields": ("enquiry_ack_text", "portfolio_ack_text")}),
    )

    def has_module_permission(self, request):
        return has_perm(request.user, "staff_manage")

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "staff_manage")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "staff_manage")

    def has_add_permission(self, request):
        return has_perm(request.user, "staff_manage") and not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = SiteSettings.get()
        from django.shortcuts import redirect

        return redirect("admin:core_sitesettings_change", obj.pk)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit(request.user, "settings:update", obj, changes={"fields": form.changed_data}, request=request)


@admin.register(AuditLog, site=staff_site)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "object_repr", "reason", "ip_address")
    list_filter = ("action", "content_type")
    search_fields = ("object_repr", "action", "object_id", "actor__email")
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in AuditLog._meta.fields]
    actions = ["export_csv"]

    def has_module_permission(self, request):
        return has_perm(request.user, "staff_manage")

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "staff_manage")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Export selected to CSV")
    def export_csv(self, request, qs):
        audit(request.user, "audit:export", None, changes={"rows": qs.count()}, request=request)
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = 'attachment; filename="audit-log.csv"'
        w = csv.writer(resp)
        w.writerow(["time", "actor", "action", "object", "reason"])
        for a in qs[:10000]:
            w.writerow([a.created_at.isoformat(), a.actor.email if a.actor else "", a.action, a.object_repr, a.reason])
        return resp


@admin.register(Report, site=staff_site)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("created_at", "model_public_id", "reason", "status")
    list_filter = ("status", "reason")
    search_fields = ("model_public_id",)
    readonly_fields = ("model_public_id", "media_id", "reason", "details", "reporter_email", "reporter", "created_at")


@admin.register(ContactMessage, site=staff_site)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "name", "topic", "handled")
    list_filter = ("topic", "handled")
    search_fields = ("name", "email")
    readonly_fields = ("name", "email", "phone", "topic", "message", "created_at")
    actions = ["mark_handled"]

    @admin.action(description="Mark handled")
    def mark_handled(self, request, qs):
        qs.update(handled=True)
        messages.success(request, "Done.")


@admin.register(Notification, site=staff_site)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "recipient", "kind", "title", "is_read")
    list_filter = ("kind", "is_read")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False
