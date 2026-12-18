from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ActionForm
from django.contrib.contenttypes.admin import GenericTabularInline
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.html import format_html

from core.audit import audit
from core.models import CommunicationLog, PrivateFile, StaffNote
from core.money import paise_to_rupees_str
from core.transitions import check_transition, transition


class EnquiryFilter(admin.SimpleListFilter):
    title = "follow-up"
    parameter_name = "overdue"

    def lookups(self, request, model_admin):
        return [("yes", "Overdue follow-up"), ("mine", "Assigned to me and open")]

    def queryset(self, request, qs):
        from django.utils import timezone
        from core.workspace import open_enquiries

        if self.value() == "yes":
            return open_enquiries(qs).filter(follow_up_date__lt=timezone.localdate())
        if self.value() == "mine":
            return open_enquiries(qs).filter(assigned_to=request.user)


class ReasonActionForm(ActionForm):
    reason = forms.CharField(required=False, label="Reason / note", widget=forms.TextInput(attrs={"size": 40}))


class TransitionAdminMixin:
    """Validates status changes made through the change form and writes an audit entry."""

    status_field = "status"

    def get_form(self, request, obj=None, **kwargs):
        Form = super().get_form(request, obj, **kwargs)
        field = self.status_field

        class F(Form):
            def clean(self_inner):
                data = super().clean()
                inst = self_inner.instance
                if not inst._state.adding and field in self_inner.changed_data:
                    original = type(inst).objects.get(pk=inst.pk)
                    try:
                        check_transition(original, data.get(field), field)
                    except ValidationError as e:
                        self_inner.add_error(field, e.messages[0])
                return data

        return F

    def save_model(self, request, obj, form, change):
        status_changed = change and self.status_field in form.changed_data
        if status_changed:
            original = type(obj).objects.get(pk=obj.pk)
            new = getattr(obj, self.status_field)
            setattr(obj, self.status_field, getattr(original, self.status_field))
            super().save_model(request, obj, form, change)
            transition(obj, new, request.user, request=request, field=self.status_field)
        else:
            super().save_model(request, obj, form, change)
        other = [f for f in form.changed_data if f != self.status_field]
        if change and other:
            audit(request.user, "admin:edit", obj, changes={"fields": other}, request=request)
        elif not change:
            audit(request.user, "admin:create", obj, request=request)


class StaffNoteInline(GenericTabularInline):
    model = StaffNote
    extra = 0
    fields = ("body", "follow_up_date", "author", "created_at")
    readonly_fields = ("author", "created_at")
    verbose_name = "Private staff note"
    verbose_name_plural = "Private staff notes (never visible to models or clients)"
    formfield_overrides = {}

    def get_formset(self, request, obj=None, **kwargs):
        fs = super().get_formset(request, obj, **kwargs)
        fs.form.base_fields["body"].widget = forms.Textarea(attrs={"rows": 2, "cols": 60})
        return fs


class CommunicationInline(GenericTabularInline):
    model = CommunicationLog
    extra = 0
    fields = ("occurred_at", "channel", "with_party", "summary", "staff")
    readonly_fields = ("staff",)
    verbose_name_plural = "Communication log"

    def get_formset(self, request, obj=None, **kwargs):
        fs = super().get_formset(request, obj, **kwargs)
        fs.form.base_fields["summary"].widget = forms.Textarea(attrs={"rows": 2, "cols": 50})
        return fs


class AttachmentInline(GenericTabularInline):
    model = PrivateFile
    extra = 0
    fields = ("purpose", "download", "uploaded_by", "created_at")
    readonly_fields = ("purpose", "download", "uploaded_by", "created_at")
    can_delete = False
    verbose_name_plural = "Attachments (private)"

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="File")
    def download(self, obj):
        return format_html('<a href="{}" target="_blank" rel="noopener">Open</a>', reverse("admin:staff_file", args=["attachment", obj.pk]))


class StampInlineAuthorMixin:
    """Fill author/staff on generic inlines."""

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for inst in instances:
            if isinstance(inst, StaffNote) and not inst.author_id:
                inst.author = request.user
            if isinstance(inst, CommunicationLog) and not inst.staff_id:
                inst.staff = request.user
            inst.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()


def money(paise):
    return paise_to_rupees_str(paise) if paise is not None else "—"


def run_action_form(request, modeladmin, obj, form_class, title, handler, intro="", details=None, submit_label="Save", initial=None):
    """Render a simple form for an object-level staff action, run handler(form) on submit."""
    back = reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])
    form = form_class(request.POST or None, request.FILES or None, initial=initial or {})
    if request.method == "POST" and form.is_valid():
        try:
            msg = handler(form)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, msg or "Done.")
            return HttpResponseRedirect(back)
    ctx = {**modeladmin.admin_site.each_context(request), "title": title, "obj": obj, "form": form, "back_url": back,
           "intro": intro, "details": details or [], "submit_label": submit_label, "opts": obj._meta}
    return render(request, "staff/action_form.html", ctx)


def get_obj(modeladmin, pk):
    return get_object_or_404(modeladmin.model, pk=pk)
