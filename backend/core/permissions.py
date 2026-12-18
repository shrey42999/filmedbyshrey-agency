from rest_framework.permissions import BasePermission

from accounts.models import User


def has_perm(user, codename):
    """Granular staff permission check, e.g. has_perm(user, 'models_review')."""
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return user.is_superuser or user.has_perm(f"core.{codename}")


class IsModel(BasePermission):
    message = "A model account is required."

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.is_active and u.role == User.ROLE_MODEL)


class IsClient(BasePermission):
    message = "A brand / client account is required."

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated and u.is_active and u.role == User.ROLE_CLIENT):
            return False
        org = u.organization
        return org is not None and org.status == "active"


def staff_verified(user):
    return bool(user and user.is_authenticated and user.is_active and user.is_staff)


class IsStaffVerified(BasePermission):
    message = "Sign in with an active staff account."

    def has_permission(self, request, view):
        return staff_verified(request.user)


def StaffPerm(codename):
    class _P(IsStaffVerified):
        message = f"Missing staff permission: {codename}"

        def has_permission(self, request, view):
            return super().has_permission(request, view) and has_perm(request.user, codename)

    _P.__name__ = f"StaffPerm_{codename}"
    return _P


def staff_allowed(user, codename):
    return has_perm(user, codename)
