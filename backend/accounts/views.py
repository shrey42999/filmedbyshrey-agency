from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import ensure_csrf_cookie
from django.utils.decorators import method_decorator
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from accounts.models import Organization, OrganizationMember, User
from catalog.models import Location
from core.audit import audit
from core.notify import email, notify_agency
from core.permissions import IsClient
from talent.models import ModelProfile

PHONE_HELP = "Enter a valid mobile number."


def normalize_phone(v):
    digits = "".join(ch for ch in (v or "") if ch.isdigit() or ch == "+")
    if digits.startswith("+"):
        core = digits[1:]
    else:
        core = digits
    if len(core) == 10 and core[0] in "6789":
        return "+91" + core
    if len(core) == 12 and core.startswith("91"):
        return "+" + core
    if 8 <= len(core) <= 15:
        return "+" + core
    raise serializers.ValidationError(PHONE_HELP)


class AuthThrottle(SimpleRateThrottle):
    """Per-IP limit for login/registration/reset endpoints (brute-force protection)."""

    scope = "auth"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def me_payload(user):
    if not user.is_authenticated:
        return {"authenticated": False}
    data = {
        "authenticated": True,
        "id": str(user.id),
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "email_verified": user.email_verified,
        "is_staff": user.is_staff,
        "unread_notifications": user.notifications.filter(is_read=False).count(),
    }
    if user.role == User.ROLE_MODEL and hasattr(user, "model_profile"):
        p = user.model_profile
        data["model"] = {"public_id": p.public_id, "status": p.status, "display_name": p.display_name}
    if user.role == User.ROLE_CLIENT and user.organization:
        o = user.organization
        data["organization"] = {"id": str(o.id), "name": o.name, "status": o.status}
    return data


class RegisterSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=User.PUBLIC_SIGNUP_ROLES)
    email = serializers.EmailField()
    phone = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, min_length=8, max_length=128)
    consent = serializers.BooleanField()
    confirm_adult = serializers.BooleanField(required=False, default=False)
    # model
    display_name = serializers.CharField(max_length=40, required=False, allow_blank=True)
    # client
    organization_name = serializers.CharField(max_length=160, required=False, allow_blank=True)
    org_type = serializers.ChoiceField(choices=Organization.TYPES, required=False)
    contact_person = serializers.CharField(max_length=120, required=False, allow_blank=True)
    city = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(kind="city", is_active=True), required=False, allow_null=True)
    website = serializers.URLField(required=False, allow_blank=True)
    industry = serializers.CharField(max_length=120, required=False, allow_blank=True)

    def validate_email(self, v):
        v = v.strip().lower()
        if User.objects.filter(email__iexact=v).exists():
            raise serializers.ValidationError("An account with this email already exists. Try signing in.")
        return v

    def validate_phone(self, v):
        return normalize_phone(v)

    def validate(self, attrs):
        if not attrs.get("consent"):
            raise serializers.ValidationError({"consent": "Please accept the terms and privacy policy."})
        if attrs["role"] == User.ROLE_MODEL and not attrs.get("confirm_adult"):
            raise serializers.ValidationError({"confirm_adult": "Model registration is currently open to adults (18+) only."})
        if attrs["role"] == User.ROLE_CLIENT:
            for f in ("organization_name", "contact_person"):
                if not attrs.get(f):
                    raise serializers.ValidationError({f: "This field is required."})
        try:
            validate_password(attrs["password"], User(email=attrs.get("email", "")))
        except Exception as e:
            raise serializers.ValidationError({"password": list(getattr(e, "messages", [str(e)]))})
        return attrs


def send_verification(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"{settings.SITE_URL}/verify-email?uid={uid}&token={token}"
    email(user.email, "Verify your email", f"Confirm your email address to finish setting up your account:\n{link}")


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(APIView):
    def get(self, request):
        return Response({"ok": True})


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(APIView):
    def get(self, request):
        data = me_payload(request.user)
        if getattr(request, "assisting_admin", None):
            data["assisted"] = True
        return Response(data)


class RegisterView(APIView):
    throttle_classes = [AuthThrottle]

    @transaction.atomic
    def post(self, request):
        s = RegisterSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        user = User.objects.create_user(email=d["email"], password=d["password"], phone=d["phone"], role=d["role"], consent_at=timezone.now())
        if d["role"] == User.ROLE_MODEL:
            ModelProfile.objects.create(user=user, display_name=(d.get("display_name") or "")[:40])
        else:
            org = Organization.objects.create(
                name=d["organization_name"], org_type=d.get("org_type") or "brand", contact_person=d["contact_person"],
                email=d["email"], phone=d["phone"], city=d.get("city"), website=d.get("website") or "", industry=d.get("industry") or "",
            )
            OrganizationMember.objects.create(organization=org, user=user, is_owner=True)
            notify_agency("New brand account", f"{org.name} registered a client account.", f"/staff/accounts/organization/{org.pk}/change/")
        audit(user, "account:register", user, changes={"role": d["role"]}, request=request)
        transaction.on_commit(lambda: send_verification(user))
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        return Response(me_payload(user), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    throttle_classes = [AuthThrottle]

    def post(self, request):
        ident = (request.data.get("email") or "").strip().lower()
        password = request.data.get("password") or ""
        user = None
        if "@" not in ident and ident:
            try:
                phone = normalize_phone(ident)
                u = User.objects.filter(phone=phone).first()
                ident = u.email if u else ""
            except serializers.ValidationError:
                ident = ""
        if ident:
            user = authenticate(request, email=ident, password=password)
        if user is None or not user.is_active:
            return Response({"detail": "Incorrect email/phone or password."}, status=400)
        if user.is_staff:
            # Staff sign in through the staff portal.
            return Response({"detail": "Staff accounts sign in at /staff/.", "staff_portal": "/staff/"}, status=400)
        login(request, user)
        return Response(me_payload(user))


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"ok": True})


class VerifyEmailView(APIView):
    throttle_classes = [AuthThrottle]

    def post(self, request):
        if request.data.get("resend"):
            if request.user.is_authenticated and not request.user.email_verified:
                send_verification(request.user)
            return Response({"ok": True})
        try:
            uid = force_str(urlsafe_base64_decode(request.data.get("uid", "")))
            user = User.objects.get(pk=uid)
        except Exception:
            return Response({"detail": "This link is invalid."}, status=400)
        if not default_token_generator.check_token(user, request.data.get("token", "")):
            return Response({"detail": "This link is invalid or has expired."}, status=400)
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        return Response({"ok": True})


class PasswordResetRequestView(APIView):
    throttle_classes = [AuthThrottle]

    def post(self, request):
        addr = (request.data.get("email") or "").strip().lower()
        user = User.objects.filter(email__iexact=addr, is_active=True).first()
        if user and not user.is_staff:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            email(user.email, "Reset your password", f"Use this link to choose a new password:\n{settings.SITE_URL}/reset-password?uid={uid}&token={token}\n\nIf you didn't ask for this, ignore this email.")
        return Response({"ok": True})  # never reveal whether an account exists


class PasswordResetConfirmView(APIView):
    throttle_classes = [AuthThrottle]

    def post(self, request):
        try:
            uid = force_str(urlsafe_base64_decode(request.data.get("uid", "")))
            user = User.objects.get(pk=uid, is_active=True, is_staff=False)
        except Exception:
            return Response({"detail": "This link is invalid."}, status=400)
        if not default_token_generator.check_token(user, request.data.get("token", "")):
            return Response({"detail": "This link is invalid or has expired."}, status=400)
        pw = request.data.get("password") or ""
        try:
            validate_password(pw, user)
        except Exception as e:
            return Response({"password": list(getattr(e, "messages", [str(e)]))}, status=400)
        user.set_password(pw)
        user.save()
        audit(user, "account:password_reset", user, request=request)
        return Response({"ok": True})


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AuthThrottle]

    def post(self, request):
        u = request.user
        if not u.check_password(request.data.get("current_password") or ""):
            return Response({"current_password": ["Current password is incorrect."]}, status=400)
        pw = request.data.get("new_password") or ""
        try:
            validate_password(pw, u)
        except Exception as e:
            return Response({"new_password": list(getattr(e, "messages", [str(e)]))}, status=400)
        u.set_password(pw)
        u.save()
        update_session_auth_hash(request, u)
        audit(u, "account:password_change", u, request=request)
        return Response({"ok": True})


class DeletionRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        u = request.user
        if u.is_staff:
            return Response({"detail": "Not available for staff accounts."}, status=400)
        u.deletion_requested_at = timezone.now()
        u.save(update_fields=["deletion_requested_at"])
        if u.role == User.ROLE_MODEL and hasattr(u, "model_profile"):
            from talent.services import set_visibility

            p = u.model_profile
            if p.status == ModelProfile.APPROVED:
                set_visibility(p, ModelProfile.HIDDEN, u, reason="Account deletion requested", request=request)
        audit(u, "account:deletion_requested", u, request=request)
        notify_agency("Account deletion requested", f"A {u.get_role_display()} account requested deletion.", f"/staff/accounts/user/{u.pk}/change/")
        return Response({"ok": True, "detail": "Your profile is hidden and the agency will process your deletion request."})


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "org_type", "contact_person", "email", "phone", "city", "website", "industry", "gst_number", "status", "verified"]
        read_only_fields = ["id", "status", "verified"]

    def validate_phone(self, v):
        return normalize_phone(v)


class MyOrganizationView(APIView):
    permission_classes = [IsClient]

    def get(self, request):
        return Response(OrganizationSerializer(request.user.organization).data)

    def patch(self, request):
        org = request.user.organization
        s = OrganizationSerializer(org, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        audit(request.user, "organization:update", org, changes={"fields": sorted(request.data.keys())}, request=request)
        return Response(s.data)
