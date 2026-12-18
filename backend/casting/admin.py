from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from casting import services
from casting.models import Booking, BookingModel, CampaignEnquiry, Contract, ContractVersion, EnquiryModel, Gig, GigApplication, Payment, Payout, Quote, QuoteLine, Shortlist
from core.admin_utils import AttachmentInline, EnquiryFilter, CommunicationInline, StaffNoteInline, StampInlineAuthorMixin, TransitionAdminMixin, get_obj, money, run_action_form
from core.audit import audit
from core.permissions import has_perm
from core.staff_site import staff_site
from core.transitions import transition


class UpcomingFilter(admin.SimpleListFilter):
    title = "schedule"
    parameter_name = "upcoming"

    def lookups(self, request, model_admin):
        return [("yes", "Confirmed in the next 14 days")]

    def queryset(self, request, qs):
        if self.value() == "yes":
            from core.workspace import upcoming_shoots
            return upcoming_shoots(qs)


class StatusInFilter(admin.SimpleListFilter):
    title = "stage group"
    parameter_name = "status__in"

    def lookups(self, request, model_admin):
        return [("checking_availability,negotiating", "Negotiating")]

    def queryset(self, request, qs):
        if self.value():
            return qs.filter(status__in=self.value().split(","))


class EnquiryModelInline(admin.TabularInline):
    model = EnquiryModel
    extra = 0
    autocomplete_fields = ("model",)
    fields = ("model", "status", "model_consent", "updated_at")
    readonly_fields = ("updated_at",)
    verbose_name_plural = "Models on this enquiry (track contact, availability, consent)"


@admin.register(CampaignEnquiry, site=staff_site)
class CampaignEnquiryAdmin(StampInlineAuthorMixin, TransitionAdminMixin, admin.ModelAdmin):
    list_display = ("reference", "title", "organization", "status", "assigned_to", "priority", "follow_up_date", "number_of_models", "created_at")
    list_filter = (EnquiryFilter, StatusInFilter, "status", "priority", "assigned_to", "project_type")
    search_fields = ("reference", "title", "organization__name")
    list_select_related = ("organization", "assigned_to")
    inlines = [EnquiryModelInline, StaffNoteInline, CommunicationInline, AttachmentInline]
    actions = ["assign_to_me"]
    readonly_fields = ("reference", "organization", "created_by", "consent_at", "created_at", "linked")
    filter_horizontal = ("languages", "categories")
    fieldsets = (
        ("Handling", {"fields": ("reference", "status", ("assigned_to", "priority", "follow_up_date"), "outcome_reason", "linked")}),
        ("Client (staff only)", {"fields": ("organization", "created_by", ("contact_name", "contact_email", "contact_phone"))}),
        ("Campaign", {"fields": ("title", "project_type", "brief", ("date_from", "date_to", "dates_tbd"), ("duration", "working_hours", "duration_tbd"),
                                  ("state", "city", "area"), "venue", "number_of_models")}),
        ("Casting requirements", {"fields": ("gender_requirement", ("age_min", "age_max"), "languages", "categories", "min_followers", "other_requirements")}),
        ("Budget & usage", {"fields": (("budget_type", "budget_paise"), "usage_channels", ("paid_usage", "usage_territory", "usage_duration"), "exclusivity")}),
        ("Logistics", {"fields": ("logistics_travel", "logistics_accommodation", "logistics_makeup", "logistics_costumes", "logistics_overtime", "notes", "consent_at", "created_at")}),
    )
    autocomplete_fields = ("state", "city", "area")

    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if not has_perm(request.user, "enquiries_assign"):
            ro.append("assigned_to")
        return ro

    @admin.display(description="Quotes / bookings")
    def linked(self, o):
        q = format_html_join("", '<li>Quote <a href="{}">{}</a> – {} – {}</li>', ((reverse("admin:casting_quote_change", args=[x.pk]), x.reference, x.get_status_display(), money(x.total_paise)) for x in o.quotes.all()))
        b = format_html_join("", '<li>Booking <a href="{}">{}</a> – {}</li>', ((reverse("admin:casting_booking_change", args=[x.pk]), x.reference, x.get_status_display()) for x in o.bookings.all()))
        return format_html('<ul>{}{}</ul><a class="button" href="{}?campaign_enquiry={}">+ New quote</a> <a class="button" href="{}?campaign_enquiry={}">+ New booking</a>',
                           q, b, reverse("admin:casting_quote_add"), o.pk, reverse("admin:casting_booking_add"), o.pk)

    @admin.action(description="Assign selected to me")
    def assign_to_me(self, request, qs):
        for e in qs:
            e.assigned_to = request.user
            e.save(update_fields=["assigned_to", "updated_at"])
            audit(request.user, "enquiry:assign", e, request=request)
            if e.status == "new":
                transition(e, "assigned", request.user, request=request)
        messages.success(request, "Assigned to you.")


class QuoteLineInline(admin.TabularInline):
    model = QuoteLine
    extra = 1
    autocomplete_fields = ("model",)
    fields = ("line_type", "description", "model", "quantity", "unit_price_paise", "model_payout_paise", "sort_order")

    def has_add_permission(self, request, obj=None):
        return obj is None or not obj.is_locked

    def has_change_permission(self, request, obj=None):
        return (obj is None or not obj.is_locked) and has_perm(request.user, "quotes_manage")

    def has_delete_permission(self, request, obj=None):
        return (obj is None or not obj.is_locked) and has_perm(request.user, "quotes_manage")


@admin.register(Quote, site=staff_site)
class QuoteAdmin(admin.ModelAdmin):
    list_display = ("reference", "parent_link", "status", "total", "valid_until", "sent_at", "created_by")
    list_filter = ("status",)
    search_fields = ("reference",)
    inlines = [QuoteLineInline]
    readonly_fields = ("reference", "version", "status", "subtotal", "total", "sent_at", "responded_at", "responded_by", "decline_reason", "created_by")
    fields = ("reference", "version", "status", "campaign_enquiry", "portfolio_enquiry", "tax_paise", "subtotal", "total", "valid_until", "message_to_client", "terms", "sent_at", "responded_at", "responded_by", "decline_reason", "created_by")
    raw_id_fields = ("campaign_enquiry", "portfolio_enquiry")
    change_form_template = "staff/object_actions_change_form.html"
    actions = ["send_selected"]

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "quotes_manage") or has_perm(request.user, "finance_reports")

    def has_add_permission(self, request):
        return has_perm(request.user, "quotes_manage")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "quotes_manage") and (obj is None or not obj.is_locked)

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)

        class F(Form):
            def clean(s):
                d = super().clean()
                ce, pe = d.get("campaign_enquiry"), d.get("portfolio_enquiry")
                if bool(ce) == bool(pe):
                    raise ValidationError("Link exactly one enquiry: a campaign enquiry or a portfolio enquiry.")
                return d

        return F

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.recalculate()
        audit(request.user, "quote:save", form.instance, changes={"total_paise": form.instance.total_paise}, request=request)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        extra_context = extra_context or {}
        if obj and obj.status == "draft":
            extra_context["object_actions"] = [("Send to client", reverse("admin:casting_quote_send", args=[obj.pk]))]
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        return [path("<uuid:pk>/send/", self.admin_site.admin_view(self.send_view), name="casting_quote_send")] + super().get_urls()

    def send_view(self, request, pk):
        obj = get_obj(self, pk)

        class F(forms.Form):
            confirm = forms.BooleanField(label="Lock this quote and send it to the client/model")

        details = [(ln.description, f"{ln.quantity} × {money(ln.unit_price_paise)} = {money(ln.amount_paise)}") for ln in obj.lines.all()] + [("Tax", money(obj.tax_paise)), ("Total", money(obj.total_paise))]
        return run_action_form(request, self, obj, F, f"Send {obj.reference}", lambda f: (services.send_quote(obj, request.user, request), "Quote sent.")[1], details=details, submit_label="Send")

    @admin.display(description="Enquiry")
    def parent_link(self, o):
        return str(o.parent)

    @admin.display(description="Subtotal")
    def subtotal(self, o):
        return money(o.subtotal_paise)

    @admin.display(description="Total")
    def total(self, o):
        return money(o.total_paise)

    @admin.action(description="Send selected draft quotes")
    def send_selected(self, request, qs):
        for q in qs:
            try:
                services.send_quote(q, request.user, request)
            except ValidationError as e:
                messages.warning(request, f"{q.reference}: {e.messages[0]}")


class BookingModelInline(admin.TabularInline):
    model = BookingModel
    extra = 0
    autocomplete_fields = ("model",)
    fields = ("model", "model_consent", "agreed_payout_paise")


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    fields = ("kind", "amount", "status", "method", "payment_reference", "paid_at")
    readonly_fields = fields
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Amount")
    def amount(self, p):
        return money(p.amount_paise)


@admin.register(Booking, site=staff_site)
class BookingAdmin(StampInlineAuthorMixin, admin.ModelAdmin):
    list_display = ("reference", "parent", "starts_at", "ends_at", "location_summary", "status", "paid")
    list_filter = (UpcomingFilter, "status")
    search_fields = ("reference", "campaign_enquiry__reference", "portfolio_enquiry__reference", "models__model__public_id")
    inlines = [BookingModelInline, PaymentInline, StaffNoteInline]
    raw_id_fields = ("campaign_enquiry", "portfolio_enquiry", "accepted_quote")
    readonly_fields = ("reference", "status", "conflict_override_reason", "created_by")
    fields = ("reference", "status", "campaign_enquiry", "portfolio_enquiry", "accepted_quote", ("starts_at", "ends_at"), "location_summary", "venue_private", "conflict_override_reason", "remaining_settlement_notes", "created_by")
    change_form_template = "staff/object_actions_change_form.html"

    def has_view_permission(self, request, obj=None):
        return request.user.is_staff

    def has_add_permission(self, request):
        return has_perm(request.user, "quotes_manage")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "quotes_manage")

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)

        class F(Form):
            def clean(s):
                d = super().clean()
                ce, pe = d.get("campaign_enquiry"), d.get("portfolio_enquiry")
                if bool(ce) == bool(pe):
                    raise ValidationError("Link exactly one enquiry.")
                if d.get("starts_at") and d.get("ends_at") and d["ends_at"] <= d["starts_at"]:
                    raise ValidationError("End must be after start.")
                q = d.get("accepted_quote")
                if q and (q.status != "accepted" or (q.campaign_enquiry_id != (ce.pk if ce else None) and q.portfolio_enquiry_id != (pe.pk if pe else None))):
                    raise ValidationError("Choose an accepted quote that belongs to this enquiry.")
                return d

        return F

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
        audit(request.user, "booking:save", obj, changes={"fields": form.changed_data}, request=request)

    @admin.display(description="Paid (net)")
    def paid(self, o):
        return money(o.paid_paise())

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        extra_context = extra_context or {}
        if obj:
            acts = []
            if obj.status == "tentative":
                acts.append(("Confirm booking", reverse("admin:casting_booking_status", args=[obj.pk, "confirmed"])))
            for st in sorted(Booking.TRANSITIONS.get(obj.status, set()) - {"confirmed"}):
                acts.append((f"Mark {dict(Booking.STATUSES)[st].lower()}", reverse("admin:casting_booking_status", args=[obj.pk, st])))
            acts.append(("+ Payment", reverse("admin:casting_payment_add") + f"?booking={obj.pk}"))
            acts.append(("+ Contract", reverse("admin:casting_contract_add") + f"?booking={obj.pk}"))
            extra_context["object_actions"] = acts
        return super().change_view(request, object_id, form_url, extra_context)

    def get_urls(self):
        return [path("<uuid:pk>/status/<str:status>/", self.admin_site.admin_view(self.status_view), name="casting_booking_status")] + super().get_urls()

    def status_view(self, request, pk, status):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "quotes_manage"):
            messages.error(request, "Permission required.")
            return self.response_post_save_change(request, obj)

        class F(forms.Form):
            reason = forms.CharField(required=status in ("cancelled", "disputed"), widget=forms.Textarea(attrs={"rows": 2}), label="Reason" if status != "confirmed" else "Conflict override reason (only if there's a schedule clash)")

        def handle(form):
            r = form.cleaned_data["reason"]
            if status == "confirmed":
                services.confirm_booking(obj, request.user, override_reason=r, request=request)
            elif status == "cancelled":
                services.cancel_booking(obj, request.user, r, request)
            else:
                transition(obj, status, request.user, reason=r, request=request)
                if status == "completed" and obj.campaign_enquiry_id:
                    services._try_parent_transition(obj.campaign_enquiry, "completed", request.user, request)
            return f"Booking {obj.reference}: {status}."

        conflicts = services.find_conflicts([bm.model_id for bm in obj.models.all()], obj.starts_at, obj.ends_at, exclude_booking=obj)
        details = [("When", f"{timezone.localtime(obj.starts_at):%d %b %Y %H:%M} – {timezone.localtime(obj.ends_at):%d %b %Y %H:%M}"),
                   ("Models", ", ".join(f"{bm.model.public_id} ({'consent ✓' if bm.model_consent else 'no consent recorded'})" for bm in obj.models.select_related("model")) or "—"),
                   ("Accepted quote", obj.accepted_quote.reference if obj.accepted_quote_id else "None"),
                   ("Payments received", money(obj.paid_paise()))]
        if conflicts:
            details.append(("⚠ Conflicts", ", ".join(f"{c.model.public_id} in {c.booking.reference}" for c in conflicts)))
        return run_action_form(request, self, obj, F, f"{obj.reference}: mark {status}", handle, details=details, submit_label="Confirm")


class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = "__all__"

    def clean(self):
        d = super().clean()
        if d.get("status") in ("paid", "partially_paid") and not (d.get("payment_reference") and d.get("paid_at") and d.get("method")):
            raise ValidationError("To mark paid, record the method, payment reference (UTR/receipt) and payment date after verifying receipt.")
        if not d.get("booking") and not d.get("portfolio_enquiry"):
            raise ValidationError("Link a booking or a portfolio enquiry.")
        return d


@admin.register(Payment, site=staff_site)
class PaymentAdmin(TransitionAdminMixin, admin.ModelAdmin):
    form = PaymentForm
    list_display = ("created_at", "kind", "amount", "status", "method", "payment_reference", "booking", "portfolio_enquiry", "reconciliation", "recorded_by")
    list_filter = ("status", "kind", "method", "reconciliation", "direction")
    search_fields = ("payment_reference", "booking__reference", "portfolio_enquiry__reference")
    raw_id_fields = ("booking", "portfolio_enquiry")
    readonly_fields = ("recorded_by", "verified_by", "verified_at", "idempotency_key", "direction")
    fields = ("booking", "portfolio_enquiry", "kind", "direction", "amount_paise", "status", "method", "payment_reference", "paid_at", "payment_link", "reconciliation", "notes", "recorded_by", "verified_by", "verified_at")

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "payments_record") or has_perm(request.user, "finance_reports")

    def has_add_permission(self, request):
        return has_perm(request.user, "payments_record")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "payments_record")

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if obj and obj.status in ("paid", "refunded"):
            ro += ["amount_paise", "kind", "booking", "portfolio_enquiry"]
        return ro

    def save_model(self, request, obj, form, change):
        if not change:
            obj.recorded_by = request.user
            obj.direction = "out" if obj.kind == "refund" else "in"
        if obj.status in ("paid", "partially_paid") and not obj.verified_by_id:
            obj.verified_by, obj.verified_at = request.user, timezone.now()
        super().save_model(request, obj, form, change)

    @admin.display(description="Amount")
    def amount(self, p):
        return money(p.amount_paise)


@admin.register(Payout, site=staff_site)
class PayoutAdmin(TransitionAdminMixin, admin.ModelAdmin):
    list_display = ("booking", "model", "amount", "status", "approved_by", "paid_at")
    list_filter = ("status",)
    raw_id_fields = ("booking",)
    autocomplete_fields = ("model",)
    readonly_fields = ("approved_by",)

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "payments_record") or has_perm(request.user, "finance_reports")

    def has_add_permission(self, request):
        return has_perm(request.user, "payments_record")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "payments_record")

    def has_delete_permission(self, request, obj=None):
        return False

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)
        can_approve = request.user.is_superuser or has_perm(request.user, "finance_reports")

        class F(Form):
            def clean(s):
                d = super().clean()
                if "status" in s.changed_data and d.get("status") in ("approved", "paid") and not can_approve:
                    raise ValidationError("Only finance/admin can approve or pay out.")
                return d

        return F

    def save_model(self, request, obj, form, change):
        if "status" in form.changed_data and obj.status == "approved":
            obj.approved_by = request.user
        super().save_model(request, obj, form, change)

    @admin.display(description="Amount")
    def amount(self, p):
        return money(p.amount_paise)


class ContractVersionInline(admin.TabularInline):
    model = ContractVersion
    extra = 1
    fields = ("version", "file", "is_signed_copy", "notes", "download", "uploaded_by", "created_at")
    readonly_fields = ("version", "download", "uploaded_by", "created_at")

    def has_change_permission(self, request, obj=None):
        return False  # versions are immutable; upload a new one

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Download")
    def download(self, v):
        if not v.pk:
            return "—"
        return format_html('<a href="{}">Download</a>', reverse("admin:staff_file", args=["contract", v.pk]))


@admin.register(Contract, site=staff_site)
class ContractAdmin(TransitionAdminMixin, admin.ModelAdmin):
    list_display = ("title", "booking", "party_type", "model", "status", "shared_with_party", "created_at")
    list_filter = ("status", "party_type", "shared_with_party")
    search_fields = ("title", "booking__reference")
    raw_id_fields = ("booking",)
    autocomplete_fields = ("model",)
    inlines = [ContractVersionInline]

    def has_module_permission(self, request):
        return has_perm(request.user, "contracts_manage")

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "contracts_manage")

    def has_add_permission(self, request):
        return has_perm(request.user, "contracts_manage")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "contracts_manage")

    def has_delete_permission(self, request, obj=None):
        return False

    def save_formset(self, request, form, formset, change):
        if formset.model is ContractVersion:
            for inst in formset.save(commit=False):
                inst.uploaded_by = request.user
                inst.save()
                audit(request.user, "contract:version", inst.contract, changes={"version": inst.version, "signed": inst.is_signed_copy}, request=request)
            return
        super().save_formset(request, form, formset, change)


@admin.register(Shortlist, site=staff_site)
class ShortlistAdmin(admin.ModelAdmin):
    list_display = ("user", "model", "created_at")
    search_fields = ("model__public_id",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False



@admin.register(Gig, site=staff_site)
class GigAdmin(admin.ModelAdmin):
    list_display = ("title", "organization", "city", "deadline", "shoot_date", "closed")
    list_filter = ("closed",)
    search_fields = ("title", "city", "organization__name")
    readonly_fields = ("organization",)

    def has_add_permission(self, request):
        return False


@admin.register(GigApplication, site=staff_site)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("gig", "model", "created_at")
    search_fields = ("gig__title", "model__public_id")
    readonly_fields = ("gig", "model", "created_at")

    def has_add_permission(self, request):
        return False
