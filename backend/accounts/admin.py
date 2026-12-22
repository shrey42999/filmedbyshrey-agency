from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.contrib.auth.admin import GroupAdmin
from django.contrib.sessions.models import Session

from django.urls import path, reverse
from django.utils.html import format_html

from accounts import assist
from accounts.models import Organization, OrganizationMember, User
from core.audit import audit
from core.permissions import has_perm
from core.staff_site import staff_site


class StaffManageMixin:
    def has_module_permission(self, request):
        return has_perm(request.user, "staff_manage")

    def has_view_permission(self, request, obj=None):
        return has_perm(request.user, "staff_manage") or has_perm(request.user, "models_private_read")

    def has_change_permission(self, request, obj=None):
        return has_perm(request.user, "staff_manage")

    def has_add_permission(self, request):
        return has_perm(request.user, "staff_manage")

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class StaffCreationForm(forms.ModelForm):
    password1 = forms.CharField(widget=forms.PasswordInput, label="Temporary password")

    class Meta:
        model = User
        fields = ("email", "phone", "role")

    def save(self, commit=True):
        u = super().save(commit=False)
        u.set_password(self.cleaned_data["password1"])
        u.is_staff = u.role in (User.ROLE_STAFF, User.ROLE_ADMIN, User.ROLE_SUPERADMIN)
        u.email_verified = True
        if commit:
            u.save()
        return u


@admin.register(User, site=staff_site)
class UserAdmin(StaffManageMixin, BaseUserAdmin):
    ordering = ("email",)
    list_display = ("email", "role", "is_staff", "is_active", "email_verified", "deletion_requested_at", "last_login")
    list_filter = ("role", "is_staff", "is_active", "groups")
    search_fields = ("email", "phone")
    add_form = StaffCreationForm
    add_fieldsets = ((None, {"fields": ("email", "phone", "role", "password1"), "description": "Create staff accounts here. Assign a permission group after saving."}),)
    fieldsets = (
        (None, {"fields": ("email", "phone", "role", "password")}),
        ("Status", {"fields": ("is_active", "email_verified", "phone_verified", "consent_at", "deletion_requested_at", "last_login", "date_joined")}),
        ("Staff permissions", {"fields": ("is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    readonly_fields = ("last_login", "date_joined", "consent_at")
    actions = ["deactivate", "revoke_sessions"]

    def get_urls(self):
        return [path("<uuid:pk>/assist/", self.admin_site.admin_view(assist.begin), name="assist")] + super().get_urls()

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return ("email", "access", *fields[1:]) if assist.can_assist(request.user) else fields

    @admin.display(description="Profile access")
    def access(self, obj):
        if assist.eligible(obj):
            return format_html('<a class="button" href="{}">Sign in as</a>', reverse("admin:assist", args=[obj.pk]))
        return "—"

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if not request.user.is_superuser:
            ro += ["is_superuser", "user_permissions"]
            if obj and obj.is_superuser:
                ro += ["is_staff", "groups", "role", "email", "is_active"]
        return ro

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit(request.user, "user:update" if change else "user:create", obj, changes={"fields": form.changed_data}, request=request)

    def _kill_sessions(self, users):
        ids = {str(u.pk) for u in users}
        for s in Session.objects.all():
            if s.get_decoded().get("_auth_user_id") in ids:
                s.delete()

    @admin.action(description="Deactivate selected accounts and sign them out")
    def deactivate(self, request, qs):
        qs = qs.exclude(is_superuser=True) if not request.user.is_superuser else qs.exclude(pk=request.user.pk)
        qs.update(is_active=False)
        self._kill_sessions(qs)
        for u in qs:
            audit(request.user, "user:deactivate", u, request=request)
        messages.success(request, "Deactivated.")

    @admin.action(description="Revoke sessions (sign out everywhere)")
    def revoke_sessions(self, request, qs):
        self._kill_sessions(qs)
        for u in qs:
            audit(request.user, "user:revoke_sessions", u, request=request)
        messages.success(request, "Sessions revoked.")


staff_site.register(Group, type("StaffGroupAdmin", (StaffManageMixin, GroupAdmin), {}))


class MemberInline(admin.TabularInline):
    model = OrganizationMember
    extra = 0
    raw_id_fields = ("user",)


@admin.register(Organization, site=staff_site)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "org_type", "city", "status", "verified", "created_at")
    list_filter = ("status", "org_type", "verified")
    search_fields = ("name", "email", "phone", "contact_person")
    inlines = [MemberInline]
    autocomplete_fields = ("city",)
    actions = ["suspend", "reactivate"]

    @admin.action(description="Suspend selected client accounts")
    def suspend(self, request, qs):
        for o in qs:
            o.status = "suspended"
            o.save(update_fields=["status", "updated_at"])
            audit(request.user, "organization:suspend", o, request=request)
        messages.success(request, "Suspended.")

    @admin.action(description="Reactivate selected client accounts")
    def reactivate(self, request, qs):
        for o in qs:
            o.status = "active"
            o.save(update_fields=["status", "updated_at"])
            audit(request.user, "organization:reactivate", o, request=request)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        audit(request.user, "organization:update", obj, changes={"fields": form.changed_data}, request=request)
