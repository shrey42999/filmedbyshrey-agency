"""Staff workspace and protected record management routes."""
from hashlib import sha256

from django import forms
from django.contrib import admin
from django.contrib.auth import authenticate, login as auth_login
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from core.audit import audit
from core.permissions import staff_verified


class LoginForm(forms.Form):
    email = forms.EmailField(max_length=254)
    password = forms.CharField(strip=False, widget=forms.PasswordInput)


class StaffAdminSite(admin.AdminSite):
    site_title = "Agency workspace"
    enable_nav_sidebar = False

    @property
    def site_header(self):
        from core.models import SiteSettings
        return SiteSettings.get().agency_name

    def has_permission(self, request):
        return staff_verified(request.user)

    def get_urls(self):
        from core.staff_views import staff_file
        from core.workspace import search
        return [
            path("files/<str:kind>/<str:pk>/", self.admin_view(staff_file), name="staff_file"),
            path("search/", self.admin_view(search), name="workspace_search"),
        ] + super().get_urls()

    def each_context(self, request):
        from core.workspace import navigation
        ctx = super().each_context(request)
        if self.has_permission(request):
            ctx.update(navigation(request, ctx["available_apps"]))
        return ctx

    def index(self, request, extra_context=None):
        from core.workspace import overview
        ctx = self.each_context(request)
        return render(request, "staff/index.html", {**ctx, **overview(request, ctx["sections"]), "title": "Overview", "overview_page": True})

    def app_index(self, request, app_label, extra_context=None):
        return HttpResponseRedirect(reverse("admin:index"))

    @method_decorator(never_cache)
    @method_decorator(csrf_protect)
    @method_decorator(sensitive_post_parameters("password"))
    def login(self, request, extra_context=None):
        home = reverse("admin:index")
        nxt = request.GET.get("next") or request.POST.get("next") or home
        if not nxt.startswith(home) or not url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
            nxt = home
        if self.has_permission(request):
            return HttpResponseRedirect(nxt)
        form = LoginForm(request.POST if request.method == "POST" else None)
        error = ""
        if form.is_valid():
            email = form.cleaned_data["email"].lower()
            key = "staff-login:" + sha256(email.encode()).hexdigest()
            if cache.get(key, 0) >= 10:
                error = "Too many attempts. Try again in 10 minutes."
            else:
                user = authenticate(request, email=email, password=form.cleaned_data["password"])
                if staff_verified(user):
                    cache.delete(key)
                    auth_login(request, user)
                    audit(user, "staff:login", user, request=request)
                    return HttpResponseRedirect(nxt)
                cache.add(key, 0, timeout=600)
                cache.incr(key)
                audit(None, "staff:login_failed", request=request)
                error = "Check your staff email and password and try again."
        return render(request, "staff/login.html", {
            "site_header": self.site_header, "form": form, "error": error, "next": nxt,
        })


staff_site = StaffAdminSite(name="admin")
