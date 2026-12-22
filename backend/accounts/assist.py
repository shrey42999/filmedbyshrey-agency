"""Time-limited delegated portal access. The authenticated session stays with staff."""
from time import time

from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User
from core.audit import audit
from core.permissions import has_perm


def can_assist(user):
    return has_perm(user, "staff_manage") and (user.is_superuser or user.role in (User.ROLE_ADMIN, User.ROLE_SUPERADMIN))


def eligible(user):
    return (user.is_active and not user.is_staff and not user.is_superuser
            and user.role in User.PUBLIC_SIGNUP_ROLES and not user.deletion_requested_at)


def begin(request, pk):
    if not can_assist(request.user):
        raise PermissionDenied
    target = get_object_or_404(User, pk=pk)
    if not eligible(target) or (target.is_client and (not target.organization or target.organization.status != "active")):
        raise PermissionDenied
    if request.method != "POST":
        from core.staff_site import staff_site
        return render(request, "staff/action_form.html", {
            **staff_site.each_context(request), "title": "Sign in as " + target.email,
            "obj": target, "back_url": reverse("admin:accounts_user_changelist"),
            "intro": f"View and edit the portal as {target.email} for up to 30 minutes. Changes are saved to their account and logged under your name. This switches the portal across this browser’s tabs.",
            "submit_label": "Sign in as " + target.email,
        })
    end(request)
    request.session["assist"] = {"id": str(pk), "until": time() + 1800, "admin": str(request.user.pk)}
    audit(request.user, "assist:start", target, request=request)
    return redirect("/model/profile" if target.is_model else "/brand/company")


def end(request):
    state = request.session.pop("assist", None)
    if state:
        audit(request.user, "assist:end", changes={"account": state["id"]}, request=request)


@require_POST
def stop(request):
    end(request)
    return JsonResponse({"ok": True})


def apply_access(request):
    state = request.session.get("assist")
    supplied = request.headers.get("X-Assist-Account")
    if not state and not supplied:
        return
    if state and (time() >= state["until"] or not can_assist(request.user) or state["admin"] != str(request.user.pk)):
        end(request)
        state = None
    if state:
        target = User.objects.filter(pk=state["id"]).first()
        if not target or not eligible(target) or (target.is_client and (not target.organization or target.organization.status != "active")):
            end(request)
            state = None
    if supplied and (not state or supplied != state["id"]):
        return JsonResponse({"detail": "Account access changed. Reload before editing."}, status=409)
    if not state:
        return
    # Delegate portal features only. Views still enforce the target's role and ownership.
    route = request.path_info.removeprefix("/api/v1/")
    read_only = request.method in ("GET", "HEAD", "OPTIONS")
    portal = route.partition("/")[0] in {
        "model", "client", "talent", "intro", "packages", "quotes", "contracts",
        "notifications", "reports", "contact", "site", "catalog",
    }
    if not (portal or (read_only and route in {"auth/me", "auth/csrf"})):
        return JsonResponse({"detail": "This action is unavailable during admin access."}, status=403)
    if not read_only and not supplied:
        return JsonResponse({"detail": "Reload the account before editing."}, status=403)
    request.assisting_admin = request.user
    request.user = target
