from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, F, Q
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from core.admin_utils import ReasonActionForm, StaffNoteInline, StampInlineAuthorMixin, get_obj, run_action_form
from core.audit import audit
from core.permissions import has_perm
from core.staff_site import staff_site
from portfolio.models import PortfolioEnquiry
from talent import media as media_lib
from talent import services
from talent.filters import format_count
from talent.models import IntroVideo, ModelBadge, ModelCategory, ModelLanguage, ModelProfile, ModelWorkLocation, ProfileMedia, ProfileReview

def thumb(media, size=90):
    if not media.private_thumb:
        return "—"
    url = reverse("admin:staff_file", args=["media", media.pk])
    return format_html('<a href="{}" target="_blank"><img src="{}" style="height:{}px;border-radius:6px;object-fit:cover"></a>', url, url, size)


class WorkLocationInline(admin.TabularInline):
    model = ModelWorkLocation
    extra = 0
    autocomplete_fields = ("location",)
    verbose_name_plural = "Preferred working locations"


class LanguageInline(admin.TabularInline):
    model = ModelLanguage
    extra = 0
    autocomplete_fields = ("language",)


class CategoryInline(admin.TabularInline):
    model = ModelCategory
    extra = 0
    autocomplete_fields = ("category",)


class MediaInlineForm(forms.ModelForm):
    class Meta:
        model = ProfileMedia
        fields = ("original", "kind", "order", "is_cover", "consent_confirmed")

    def clean(self):
        d = super().clean()
        if not self.instance._state.adding and "original" in self.changed_data:
            raise ValidationError("Upload a new photo instead of replacing the original.")
        if self.instance._state.adding and d.get("original"):
            if not d.get("consent_confirmed"):
                raise ValidationError("Confirm the model consented to publishing this photo.")
            try:
                self._img, _ = media_lib.inspect_upload(d["original"], 25)
            except media_lib.MediaError as e:
                raise ValidationError(str(e))
        return d


class MediaInline(admin.TabularInline):
    model = ProfileMedia
    form = MediaInlineForm
    can_delete = False
    max_num = 4
    extra = 0
    fields = ("preview", "original", "kind", "order", "is_cover", "consent_confirmed", "original_link")
    readonly_fields = ("preview", "original_link")
    verbose_name_plural = "Portfolio photos (add Filmed by Shrey shoot outputs here)"

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields

    @admin.display(description="Preview")
    def preview(self, m):
        return thumb(m) if m.pk else "—"

    @admin.display(description="Original")
    def original_link(self, m):
        if not m.pk or not has_perm(self._request.user, "models_private_read"):
            return "—"
        return format_html('<a href="{}" target="_blank">Original</a>', reverse("admin:staff_file", args=["media_original", m.pk]))

    def get_formset(self, request, obj=None, **kwargs):
        self._request = request
        return super().get_formset(request, obj, **kwargs)


class BadgeInline(admin.TabularInline):
    model = ModelBadge
    fk_name = "model"
    extra = 0
    can_delete = False
    fields = ("badge_type", "source", "status_label", "started_at", "expires_at", "reason", "assigned_by", "revoked_at")
    readonly_fields = fields
    verbose_name_plural = "Badge history (use 'Grant badge' / 'Revoke' buttons above)"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Status")
    def status_label(self, b):
        return "Active" if b.currently_active else ("Expired" if b.is_active else "Revoked")


class ReviewInline(admin.TabularInline):
    model = ProfileReview
    extra = 0
    can_delete = False
    fields = ("created_at", "decision", "reviewer", "message_to_model", "internal_notes")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


class StatusInFilter(admin.SimpleListFilter):
    title = "review queue"
    parameter_name = "status__in"

    def lookups(self, request, model_admin):
        return [("submitted,under_review", "Pending review")]

    def queryset(self, request, qs):
        if self.value():
            return qs.filter(status__in=self.value().split(","))


class PendingFilter(admin.SimpleListFilter):
    title = "pending edits"
    parameter_name = "pending"

    def lookups(self, request, model_admin):
        return [("yes", "Has edits awaiting review")]

    def queryset(self, request, qs):
        if self.value() == "yes":
            return qs.exclude(pending_changes={})


class FollowerFilter(admin.SimpleListFilter):
    title = "follower update"
    parameter_name = "followers"

    def lookups(self, request, model_admin):
        return [("pending", "Reported count differs from approved")]

    def queryset(self, request, qs):
        if self.value() == "pending":
            return qs.filter(followers_reported__isnull=False).exclude(followers_reported=F("instagram_followers"))


class BadgeFilter(admin.SimpleListFilter):
    title = "badge"
    parameter_name = "badge"

    def lookups(self, request, model_admin):
        return [("featured", "Featured"), ("verified", "Verified")]

    def queryset(self, request, qs):
        if self.value() == "featured":
            return qs.filter(is_featured=True)
        if self.value() == "verified":
            return qs.filter(is_verified=True)


class ReviewForm(forms.Form):
    decision = forms.ChoiceField(choices=[("approved", "Approve & publish"), ("changes_requested", "Request changes"), ("rejected", "Reject")])
    approve_pending_media = forms.BooleanField(required=False, initial=True, label="Approve pending intro video with this profile")
    message = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Message to model (required for changes/reject)")
    internal_notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Internal notes (staff only)")


class VisibilityForm(forms.Form):
    status = forms.ChoiceField(choices=[("approved", "Restore to live"), ("hidden", "Hide"), ("suspended", "Suspend"), ("archived", "Archive")])
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))


class BadgeForm(forms.Form):
    badge_type = forms.ChoiceField(choices=ModelBadge.TYPES)
    source = forms.ChoiceField(choices=ModelBadge.SOURCES)
    portfolio_enquiry = forms.ModelChoiceField(queryset=PortfolioEnquiry.objects.none(), required=False, help_text="Required for 'Filmed by Shrey portfolio shoot'")
    expires_at = forms.DateTimeField(required=False, help_text="Blank = package/site default (or no expiry). Format: YYYY-MM-DD HH:MM")
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), help_text="Recorded in the audit log with your name and the date")


class RevokeForm(forms.Form):
    badge = forms.ModelChoiceField(queryset=ModelBadge.objects.none())
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))


class FollowersForm(forms.Form):
    count = forms.IntegerField(min_value=0, label="Approved follower count (exact integer)")
    status = forms.ChoiceField(choices=[("self_reported", "Self-reported, reviewed"), ("agency_checked", "Agency checked on Instagram")])


class PendingForm(forms.Form):
    action = forms.ChoiceField(choices=[("apply", "Publish these edits"), ("discard", "Discard edits")])
    message = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Message to model (required when discarding)")


class ProfileAdminForm(forms.ModelForm):
    class Meta:
        model = ModelProfile
        fields = "__all__"
        labels = {"session_rate_paise": "Session rate (₹)", "additional_rates": "Additional rates (₹)"}
        help_texts = {
            "session_rate_paise": "Enter rupees, for example 25000 for ₹25,000.",
            "additional_rates": 'Example [{"unit": "half_day", "amount": 5000}]',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "session_rate_paise" in self.fields:
            self.fields["session_rate_paise"] = forms.DecimalField(
                label="Session rate (₹)", required=False, min_value=0, max_value=100000000,
                decimal_places=2, help_text=self.Meta.help_texts["session_rate_paise"])
            if self.instance.session_rate_paise is not None:
                from decimal import Decimal
                self.initial["session_rate_paise"] = Decimal(self.instance.session_rate_paise) / 100
        if "additional_rates" in self.fields:
            self.initial["additional_rates"] = [
                {"unit": rate["unit"], "amount": rate["amount_paise"] / 100}
                for rate in self.instance.additional_rates or []
            ]

    def clean_session_rate_paise(self):
        from core.money import rupees_to_paise
        return rupees_to_paise(self.cleaned_data["session_rate_paise"])

    def clean_additional_rates(self):
        from core.money import rupees_to_paise
        rates = self.cleaned_data["additional_rates"] or []
        if not isinstance(rates, list) or len(rates) > 6:
            raise ValidationError("Enter up to six rates.")
        result = []
        for rate in rates:
            if (not isinstance(rate, dict) or not isinstance(rate.get("unit"), str) or not rate["unit"].strip()
                    or type(rate.get("amount")) not in (int, float) or not 0 <= rate["amount"] <= 100000000):
                raise ValidationError("Each rate needs a unit and an amount in rupees.")
            result.append({"unit": rate["unit"], "amount_paise": rupees_to_paise(rate["amount"])})
        return result

    def clean(self):
        data = super().clean()
        state, city = data.get("current_state"), data.get("current_city")
        if bool(state) != bool(city) or (city and city.parent_id != state.pk):
            raise ValidationError("Select a current city in the selected state, or leave both blank.")
        return data


@admin.register(ModelProfile, site=staff_site)
class ModelProfileAdmin(StampInlineAuthorMixin, admin.ModelAdmin):
    form = ProfileAdminForm
    list_display = ("public_id", "display_name", "status", "current_city", "home_city", "followers", "badges_col", "photos_col", "edits_col", "submitted_at")
    list_filter = (StatusInFilter, "status", BadgeFilter, PendingFilter, FollowerFilter, "followers_status", "gender", "experience_level", "home_state")
    list_select_related = ("home_city", "current_city", "user")
    search_fields = ("public_id", "display_name")  # private fields added per-permission below
    ordering = ("-submitted_at", "-created_at")
    inlines = [MediaInline, LanguageInline, CategoryInline, WorkLocationInline, BadgeInline, ReviewInline, StaffNoteInline]
    autocomplete_fields = ("current_city", "current_state", "home_state", "home_city", "home_area")
    actions = ["approve_selected", "hide_selected", "suspend_selected"]
    action_form = ReasonActionForm
    change_form_template = "staff/modelprofile_change_form.html"
    readonly_fields = ("public_id", "status", "user_link", "approved_at", "submitted_at", "pending_changes_display", "followers_reported", "followers_checked_at", "review_message", "age_display", "account_contact")

    def get_queryset(self, request):
        return super().get_queryset(request).with_badges().annotate(
            n_approved=Count("media", filter=Q(media__moderation_state="approved")),
        )

    def get_search_fields(self, request):
        base = ("public_id", "display_name")
        if has_perm(request.user, "models_private_read"):
            return base + ("legal_name", "user__email", "user__phone", "instagram_handle")
        return base

    def get_fieldsets(self, request, obj=None):
        sets = [
            ("Status", {"fields": ("public_id", "status", "user_link", "submitted_at", "approved_at", "review_message", "pending_changes_display")}),
            ("Client-facing profile", {"fields": ("display_name", ("gender", "gender_description"), "age_display", ("home_state", "home_city", "home_area"), ("current_state", "current_city"), "travel_preference",
                                                   ("experience_level", "experience_years"), "experience_notes", ("height_cm", "measurements", "show_measurements"),
                                                   ("appearance", "show_appearance"), "bio", "skills", ("availability_notes", "available_from"))}),
            ("Instagram reach (only the approved count is client-facing)", {"fields": (("followers_reported", "instagram_followers"), ("followers_status", "followers_checked_at"))}),
        ]
        if has_perm(request.user, "models_private_read"):
            sets.append(("Private (authorized staff only)", {"fields": ("account_contact", "legal_name", "date_of_birth", ("session_rate_paise", "session_hours"), "additional_rates", ("instagram_handle", "instagram_url"), "publish_consent_at")}))
        return sets

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if not has_perm(request.user, "models_review"):
            ro += [f.name for f in ModelProfile._meta.fields]
        ro += ["instagram_followers", "followers_status"]  # use the 'Approve followers' action (audited)
        return ro

    def change_view(self, request, object_id, form_url="", extra_context=None):
        obj = self.get_object(request, object_id)
        if obj and has_perm(request.user, "models_private_read"):
            audit(request.user, "model:view_private", obj, request=request)
        extra_context = extra_context or {}
        if obj:
            extra_context["model_actions"] = [
                ("Review / publish", "review"), ("Visibility", "visibility"), ("Grant badge", "badge"),
                ("Revoke badge", "revoke"), ("Approve followers", "followers"),
            ] + ([("Review pending edits", "pending")] if obj.pending_changes else [])
            extra_context["public_url"] = f"/talent/{obj.public_id}" if obj.status == "approved" else None
        return super().change_view(request, object_id, form_url, extra_context)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and form.changed_data:
            audit(request.user, "model:staff_edit", obj, changes={"fields": form.changed_data}, request=request)

    def save_formset(self, request, form, formset, change):
        if formset.model is ProfileMedia:
            instances = formset.save(commit=False)
            for f in formset.forms:
                inst = f.instance
                if inst in instances:
                    is_new = inst.pk is None or getattr(inst, "_state").adding
                    if is_new and hasattr(f, "_img"):
                        inst.uploaded_by_staff = True
                        media_lib.make_derivatives(inst, f._img)
                    if is_new:
                        services.save_photo(inst)
                    else:
                        inst.save()
                    if inst.is_cover:
                        ProfileMedia.objects.filter(model=inst.model).exclude(pk=inst.pk).update(is_cover=False)
            return
        super().save_formset(request, form, formset, change)

    # ----- columns
    @admin.display(description="Followers")
    def followers(self, o):
        s = format_count(o.instagram_followers) or "—"
        if o.followers_reported is not None and o.followers_reported != o.instagram_followers:
            s += f" (reported {format_count(o.followers_reported)})"
        return s

    @admin.display(description="Badges")
    def badges_col(self, o):
        out = []
        if o.is_featured:
            out.append("★ Featured")
        if o.is_verified:
            out.append("✓ Verified")
        return ", ".join(out) or "—"

    @admin.display(description="Photos")
    def photos_col(self, o):
        return o.n_approved

    @admin.display(description="Edits", boolean=True)
    def edits_col(self, o):
        return bool(o.pending_changes)

    @admin.display(description="Account")
    def user_link(self, o):
        return format_html('<a href="{}">{}</a>', reverse("admin:accounts_user_change", args=[o.user_id]), "Login account") if has_perm(self._req.user, "models_private_read") else "Restricted"

    @admin.display(description="Email / phone")
    def account_contact(self, o):
        return f"{o.user.email} · {o.user.phone}"

    @admin.display(description="Age")
    def age_display(self, o):
        return o.age if o.age is not None else "—"

    @admin.display(description="Edits awaiting review")
    def pending_changes_display(self, o):
        if not o.pending_changes:
            return "None"
        rows = [(k, str(getattr(o, k, "")), str(v)) for k, v in o.pending_changes.items() if not k.startswith("_")]
        return format_html("<table><tr><th>Field</th><th>Live</th><th>Proposed</th></tr>{}</table>", format_html_join("", "<tr><td>{}</td><td>{}</td><td><b>{}</b></td></tr>", rows))

    def get_form(self, request, obj=None, **kwargs):
        self._req = request
        return super().get_form(request, obj, **kwargs)

    # ----- object actions
    def get_urls(self):
        w = self.admin_site.admin_view
        return [
            path("<uuid:pk>/review/", w(self.review_view), name="talent_review"),
            path("<uuid:pk>/visibility/", w(self.visibility_view), name="talent_visibility"),
            path("<uuid:pk>/badge/", w(self.badge_view), name="talent_badge"),
            path("<uuid:pk>/revoke/", w(self.revoke_view), name="talent_revoke"),
            path("<uuid:pk>/followers/", w(self.followers_view), name="talent_followers"),
            path("<uuid:pk>/pending/", w(self.pending_view), name="talent_pending"),
        ] + super().get_urls()

    def review_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "models_review"):
            messages.error(request, "You don't have permission to review profiles.")
            return self.response_post_save_change(request, obj)
        probs = services.submission_problems(obj)
        details = [("Status", obj.get_status_display()), ("Photos", obj.media.filter(moderation_state="approved").count()),
                   ("Checklist", "\n".join(probs) if probs else "Complete")]

        @transaction.atomic
        def handle(form):
            d = form.cleaned_data
            profile = ModelProfile.objects.select_for_update().get(pk=obj.pk)
            if profile.status != obj.status:
                raise ValidationError("The profile status changed. Reload before reviewing.")
            if profile.status == ModelProfile.DRAFT and d["decision"] == "approved":
                profile = services.submit_for_review(profile, request.user, request, immediate_review=True)
            services.review_profile(profile, d["decision"], request.user, d["message"], d["internal_notes"], d["approve_pending_media"], request)
            return f"Profile {obj.public_id}: {d['decision'].replace('_', ' ')}."

        intro = ""
        if obj.status == ModelProfile.DRAFT:
            intro = "Approve & publish submits this draft and publishes it in one step if the checklist is complete. The intro video is optional."
        return run_action_form(request, self, obj, ReviewForm, f"Review {obj.public_id}", handle,
                               intro=intro, details=details, submit_label="Save decision")

    def visibility_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "models_review"):
            messages.error(request, "Permission required.")
            return self.response_post_save_change(request, obj)
        return run_action_form(request, self, obj, VisibilityForm, f"Visibility – {obj.public_id}",
                               lambda f: (services.set_visibility(obj, f.cleaned_data["status"], request.user, f.cleaned_data["reason"], request), "Visibility updated.")[1],
                               intro=f"Current status: {obj.get_status_display()}")

    def badge_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "badges_manage"):
            messages.error(request, "You don't have permission to manage badges.")
            return self.response_post_save_change(request, obj)

        class F(BadgeForm):
            def __init__(s, *a, **k):
                super().__init__(*a, **k)
                s.fields["portfolio_enquiry"].queryset = PortfolioEnquiry.objects.filter(model=obj)

        def handle(form):
            d = form.cleaned_data
            services.grant_badge(obj, d["badge_type"], d["source"], d["reason"], request.user, d["expires_at"], d["portfolio_enquiry"], request)
            return "Badge granted."

        return run_action_form(request, self, obj, F, f"Grant badge – {obj.public_id}", handle,
                               intro="Verified = identity/profile checked under the verification policy. Featured = agency-approved, delivered Filmed by Shrey portfolio shoot. They are independent.")

    def revoke_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "badges_manage"):
            messages.error(request, "Permission required.")
            return self.response_post_save_change(request, obj)

        class F(RevokeForm):
            def __init__(s, *a, **k):
                super().__init__(*a, **k)
                s.fields["badge"].queryset = ModelBadge.objects.filter(model=obj, is_active=True)

        return run_action_form(request, self, obj, F, f"Revoke badge – {obj.public_id}",
                               lambda f: (services.revoke_badge(f.cleaned_data["badge"], request.user, f.cleaned_data["reason"], request), "Badge revoked.")[1])

    def followers_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "models_review"):
            messages.error(request, "Permission required.")
            return self.response_post_save_change(request, obj)
        details = [("Model reported", obj.followers_reported), ("Currently approved", obj.instagram_followers)]
        if has_perm(request.user, "models_private_read"):
            details.append(("Instagram", f"@{obj.instagram_handle} {obj.instagram_url}"))
        return run_action_form(request, self, obj, FollowersForm, f"Approve followers – {obj.public_id}",
                               lambda f: (services.approve_followers(obj, f.cleaned_data["count"], f.cleaned_data["status"], request.user, request), "Follower count updated.")[1],
                               details=details, initial={"count": obj.followers_reported, "status": "self_reported"})

    def pending_view(self, request, pk):
        obj = get_obj(self, pk)
        if not has_perm(request.user, "models_review"):
            messages.error(request, "Permission required.")
            return self.response_post_save_change(request, obj)
        details = [(k, f"{getattr(obj, k, '(list)')}  →  {v}") for k, v in obj.pending_changes.items() if not k.startswith("_")]

        def handle(form):
            d = form.cleaned_data
            if d["action"] == "apply":
                services.apply_pending_changes(obj, request.user, request, d["message"])
                return "Edits published."
            if not d["message"]:
                raise ValidationError("Tell the model why the edits weren't published.")
            services.discard_pending_changes(obj, request.user, d["message"], request)
            return "Edits discarded."

        return run_action_form(request, self, obj, PendingForm, f"Pending edits – {obj.public_id}", handle, details=details)

    # ----- bulk actions
    @admin.action(description="Approve & publish selected")
    def approve_selected(self, request, qs):
        if not has_perm(request.user, "models_review"):
            return messages.error(request, "Permission required.")
        ok = 0
        for p in qs:
            try:
                services.review_profile(p, "approved", request.user, internal_notes=request.POST.get("reason", ""), approve_pending_media=True, request=request)
                ok += 1
            except ValidationError as e:
                messages.warning(request, f"{p.public_id}: {'; '.join(e.messages)}")
        messages.success(request, f"Approved {ok} profile(s).")

    def _bulk_vis(self, request, qs, status):
        if not has_perm(request.user, "models_review"):
            return messages.error(request, "Permission required.")
        reason = request.POST.get("reason", "")
        if not reason:
            return messages.error(request, "Enter a reason in the box next to the action.")
        for p in qs:
            try:
                services.set_visibility(p, status, request.user, reason, request)
            except ValidationError as e:
                messages.warning(request, f"{p.public_id}: {e.messages[0]}")

    @admin.action(description="Hide selected (enter reason)")
    def hide_selected(self, request, qs):
        self._bulk_vis(request, qs, "hidden")

    @admin.action(description="Suspend selected (enter reason)")
    def suspend_selected(self, request, qs):
        self._bulk_vis(request, qs, "suspended")


@admin.register(ProfileMedia, site=staff_site)
class ProfileMediaAdmin(admin.ModelAdmin):
    """Read-only profile gallery."""

    list_display = ("preview", "model_link", "kind", "uploaded_by_staff", "created_at")
    list_filter = ("kind", "uploaded_by_staff")
    search_fields = ("model__public_id",)
    actions = None
    list_per_page = 40

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "models_review")

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("model")

    @admin.display(description="Photo")
    def preview(self, m):
        return thumb(m, 120)

    @admin.display(description="Model")
    def model_link(self, m):
        return format_html('<a href="{}">{}</a>', reverse("admin:talent_modelprofile_change", args=[m.model_id]), m.model.public_id)


@admin.register(ModelBadge, site=staff_site)
class ModelBadgeAdmin(admin.ModelAdmin):
    list_display = ("model", "badge_type", "source", "is_active", "started_at", "expires_at", "assigned_by")
    list_filter = ("badge_type", "is_active", "source")
    search_fields = ("model__public_id",)
    readonly_fields = [f.name for f in ModelBadge._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False



@admin.register(IntroVideo, site=staff_site)
class IntroAdmin(admin.ModelAdmin):
    list_display = ("model", "preview", "state", "created_at")
    list_filter = ("state",)
    list_select_related = ("model",)
    search_fields = ("model__public_id", "model__display_name")
    actions = ("approve", "reject")
    fields = readonly_fields = ("model", "preview", "state", "created_at")

    def has_module_permission(self, request):
        return has_perm(request.user, "models_review")

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    has_delete_permission = has_change_permission

    @admin.display(description="Intro video")
    def preview(self, obj):
        if obj.state not in ("pending", "approved"):
            return "—"
        return format_html('<video controls playsinline preload="none" width="240" style="max-height:240px" src="/api/v1/intro/{}"></video>', obj.pk)

    @admin.action(description="Approve selected introductions", permissions=["view"])
    def approve(self, request, queryset):
        self.moderate(request, queryset, "approved")

    @admin.action(description="Reject selected introductions", permissions=["view"])
    def reject(self, request, queryset):
        self.moderate(request, queryset, "rejected")

    def moderate(self, request, queryset, state):
        from django.db import transaction
        from core.notify import notify

        with transaction.atomic():
            count = 0
            for video in queryset.select_for_update().filter(state__in=["pending", "approved"]).exclude(state=state):
                video.state = state
                video.save()
                audit(request.user, f"intro:{state}", video, request=request)
                notify(video.model.user, "intro_review", f"Intro video {state}",
                       "Please upload a replacement." if state == "rejected" else "Your intro has been approved.",
                       "/model/photos", send_email=False)
                count += 1
        self.message_user(request, f"{count} intro video(s) {state}.")
