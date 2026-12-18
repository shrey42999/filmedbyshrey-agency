from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from core.admin_utils import AttachmentInline, EnquiryFilter, CommunicationInline, StaffNoteInline, StampInlineAuthorMixin, TransitionAdminMixin, money
from core.audit import audit
from core.permissions import has_perm
from core.staff_site import staff_site
from portfolio.models import PackageImage, PortfolioEnquiry, PortfolioPackage


class PackageImageInline(admin.TabularInline):
    model = PackageImage
    extra = 0


@admin.register(PortfolioPackage, site=staff_site)
class PortfolioPackageAdmin(admin.ModelAdmin):
    list_display = ("number", "name", "price", "edited_photos", "reels", "makeup", "dress_jewellery", "featured_eligible", "is_active", "version")
    list_editable = ("is_active",)
    list_display_links = ("number", "name")
    prepopulated_fields = {"slug": ("name",)}
    inlines = [PackageImageInline]
    readonly_fields = ("version",)
    fieldsets = (
        (None, {"fields": (("number", "name", "slug"), "price_paise", "summary", ("is_active", "is_highlighted", "sort_order"), "version")}),
        ("Deliverables", {"fields": (("edited_photos", "reels"), "makeup", "dress_jewellery", "inclusions", "exclusions", "terms"),
                          "description": "Only list what the package actually includes. Inclusions/exclusions are JSON lists of strings."}),
        ("Featured eligibility (owner policy)", {"fields": ("featured_eligible", "featured_validity_days")}),
    )

    @admin.display(description="Price")
    def price(self, o):
        return money(o.price_paise)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit(request.user, "package:update" if change else "package:create", obj, changes={"fields": form.changed_data}, request=request)


@admin.register(PortfolioEnquiry, site=staff_site)
class PortfolioEnquiryAdmin(StampInlineAuthorMixin, TransitionAdminMixin, admin.ModelAdmin):
    list_display = ("reference", "model_link", "package_name", "price_snapshot", "city", "preferred_date", "status", "assigned_to", "follow_up_date", "created_at")
    list_filter = (EnquiryFilter, "status", "priority", "assigned_to", "package")
    search_fields = ("reference", "model__public_id")
    list_select_related = ("model", "city", "assigned_to")
    autocomplete_fields = ()
    readonly_fields = ("reference", "model_link", "package", "package_snapshot_display", "price_snapshot", "preferred_date", "alternate_date", "city", "theme", "notes", "created_at", "quotes_links")
    fieldsets = (
        ("Request", {"fields": ("reference", "model_link", "package", "package_snapshot_display", "price_snapshot", ("preferred_date", "alternate_date"), "city", "theme", "notes", "created_at")}),
        ("Handling", {"fields": ("status", ("assigned_to", "priority", "follow_up_date"), "scheduled_at", "final_price_paise", "eligible_for_featured", "quotes_links")}),
    )
    inlines = [StaffNoteInline, CommunicationInline, AttachmentInline]
    actions = ["assign_to_me"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="Model")
    def model_link(self, o):
        return format_html('<a href="{}">{}</a>', reverse("admin:talent_modelprofile_change", args=[o.model_id]), o.model.public_id)

    @admin.display(description="Package")
    def package_name(self, o):
        return o.package_snapshot.get("name")

    @admin.display(description="Price at enquiry")
    def price_snapshot(self, o):
        return money(o.price_paise_snapshot)

    @admin.display(description="Package as enquired")
    def package_snapshot_display(self, o):
        s = o.package_snapshot
        return f"{s.get('number')} {s.get('name')} · {s.get('edited_photos')} edited photos · {s.get('reels')} reel(s) · makeup: {s.get('makeup')} · dress & jewellery: {'yes' if s.get('dress_jewellery') else 'no'} (v{s.get('version')})"

    @admin.display(description="Quotes / bookings / payments")
    def quotes_links(self, o):
        add_q = reverse("admin:casting_quote_add") + f"?portfolio_enquiry={o.pk}"
        add_b = reverse("admin:casting_booking_add") + f"?portfolio_enquiry={o.pk}"
        add_p = reverse("admin:casting_payment_add") + f"?portfolio_enquiry={o.pk}"
        items = format_html_join("", '<li><a href="{}">{}</a> – {} – {}</li>', ((reverse("admin:casting_quote_change", args=[q.pk]), q.reference, q.get_status_display(), money(q.total_paise)) for q in o.quotes.all()))
        bookings = format_html_join("", '<li>Booking <a href="{}">{}</a> – {}</li>', ((reverse("admin:casting_booking_change", args=[b.pk]), b.reference, b.get_status_display()) for b in o.bookings.all()))
        return format_html('<ul>{}{}</ul><a class="button" href="{}">+ Quote</a> <a class="button" href="{}">+ Booking</a> <a class="button" href="{}">+ Payment</a>', items, bookings, add_q, add_b, add_p)

    @admin.action(description="Assign selected to me")
    def assign_to_me(self, request, qs):
        for e in qs:
            e.assigned_to = request.user
            e.save(update_fields=["assigned_to", "updated_at"])
            audit(request.user, "enquiry:assign", e, request=request)
        messages.success(request, "Assigned.")

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if not has_perm(request.user, "enquiries_assign"):
            ro.append("assigned_to")
        return ro
