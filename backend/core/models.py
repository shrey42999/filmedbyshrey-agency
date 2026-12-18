import uuid

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.db import models

from core.storage import RandomName, private_storage, public_storage


class TimeStamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SiteSettings(models.Model):
    """Singleton holding owner-configurable business policies (SRS section 16)."""

    GUEST_PREVIEW = "preview"
    GUEST_LOGIN = "login"
    GUEST_OPEN = "open"
    GUEST_CHOICES = [
        (GUEST_PREVIEW, "Guests see preview cards; full profiles need a brand login"),
        (GUEST_LOGIN, "Brand login required to see any model"),
        (GUEST_OPEN, "Guests can view full approved profiles"),
    ]
    PRICE_QUOTE = "request_quote"
    PRICE_RATE = "rate"
    PRICE_AGENCY = "agency_rate"
    PRICE_CHOICES = [
        (PRICE_QUOTE, "Request quotation (no amount shown)"),
        (PRICE_RATE, "Show the model's own session rate"),
        (PRICE_AGENCY, "Show an agency-adjusted rate (rate + markup)"),
    ]
    DISPLAY_ALIAS = "alias"
    DISPLAY_ID = "id"
    DISPLAY_CHOICES = [(DISPLAY_ALIAS, "Approved alias / first name"), (DISPLAY_ID, "Model ID only")]

    agency_name = models.CharField(max_length=120, default="filmedbyshrey")
    tagline = models.CharField(max_length=200, default="A managed modeling & casting agency")
    photography_partner = models.CharField(max_length=120, default="Filmed by Shrey")
    support_email = models.EmailField(blank=True)
    support_phone = models.CharField(max_length=30, blank=True)
    whatsapp_number = models.CharField(max_length=30, blank=True)
    office_city = models.CharField(max_length=80, blank=True)
    hero_image = models.ImageField(storage=public_storage, upload_to=RandomName("site"), blank=True, max_length=300,
                                   help_text="Rights-cleared editorial photo for the home page (portrait orientation works best)")
    hero_image_alt = models.CharField(max_length=160, blank=True)

    guest_access = models.CharField(max_length=10, choices=GUEST_CHOICES, default=GUEST_PREVIEW)
    price_visibility = models.CharField(max_length=20, choices=PRICE_CHOICES, default=PRICE_QUOTE)
    agency_markup_percent = models.PositiveSmallIntegerField(default=0, help_text="Used only with agency-adjusted rate")
    display_name_mode = models.CharField(max_length=10, choices=DISPLAY_CHOICES, default=DISPLAY_ALIAS)

    min_model_age = models.PositiveSmallIntegerField(default=18)
    min_photos_to_publish = models.PositiveSmallIntegerField(default=3)
    max_photos = models.PositiveSmallIntegerField(default=20)
    max_photo_mb = models.PositiveSmallIntegerField(default=10)
    appearance_filter_enabled = models.BooleanField(
        default=False, help_text="Keep off until owner and legal/fairness review approve a casting use case"
    )
    featured_default_validity_days = models.PositiveIntegerField(
        null=True, blank=True, help_text="Blank = lifetime (owner policy pending)"
    )
    enquiry_ack_text = models.TextField(
        default="Thank you. Our casting team will review your enquiry and contact you privately to discuss next steps."
    )
    portfolio_ack_text = models.TextField(
        default="Thank you. Our team will contact you privately to confirm your shoot details, date and payment."
    )
    featured_policy_text = models.TextField(
        default="Models who complete an agency-approved professional portfolio shoot with Filmed by Shrey become "
        "eligible for a Featured profile. Featured status is granted by the agency after the shoot is delivered."
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Site settings & policies"
        verbose_name_plural = "Site settings & policies"
        permissions = [
            ("models_review", "Can review and approve model profiles"),
            ("models_private_read", "Can read private model details"),
            ("badges_manage", "Can assign and revoke verified/featured badges"),
            ("enquiries_assign", "Can assign enquiries to staff"),
            ("quotes_manage", "Can create and send quotations"),
            ("payments_record", "Can record and verify payments and payouts"),
            ("contracts_manage", "Can manage contracts"),
            ("staff_manage", "Can manage staff accounts and permissions"),
            ("finance_reports", "Can view financial reports and exports"),
        ]

    def __str__(self):
        return "Site settings"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete("site_settings")

    @classmethod
    def get(cls):
        obj = cache.get("site_settings")
        if obj is None:
            obj, _ = cls.objects.get_or_create(pk=1)
            cache.set("site_settings", obj, 60)
        return obj


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=80, db_index=True)
    content_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.SET_NULL)
    object_id = models.CharField(max_length=64, blank=True, db_index=True)
    object_repr = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor} {self.action} {self.object_repr}"


class Notification(models.Model):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=60)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    link = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class StaffNote(models.Model):
    """Private staff notes. Never serialized to model or client APIs."""

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    target = GenericForeignKey("content_type", "object_id")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    body = models.TextField()
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]


class CommunicationLog(models.Model):
    CHANNELS = [("phone", "Phone"), ("email", "Email"), ("whatsapp", "WhatsApp"), ("meeting", "Meeting"), ("other", "Other")]
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    target = GenericForeignKey("content_type", "object_id")
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    channel = models.CharField(max_length=12, choices=CHANNELS)
    with_party = models.CharField(max_length=20, choices=[("client", "Client"), ("model", "Model"), ("other", "Other")])
    summary = models.TextField()
    occurred_at = models.DateTimeField()

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]


class Report(TimeStamped):
    """Public reporting / takedown requests about a profile or image."""

    STATUS = [("new", "New"), ("reviewing", "Reviewing"), ("actioned", "Actioned"), ("dismissed", "Dismissed")]
    REASONS = [
        ("impersonation", "Impersonation / not me"),
        ("consent", "Image published without consent"),
        ("contact_info", "Contains contact details"),
        ("inappropriate", "Inappropriate content"),
        ("other", "Other"),
    ]
    model_public_id = models.CharField(max_length=20, blank=True)
    media_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=20, choices=REASONS)
    details = models.TextField(blank=True)
    reporter_email = models.EmailField(blank=True)
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=12, choices=STATUS, default="new")


class ContactMessage(TimeStamped):
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    topic = models.CharField(
        max_length=20,
        choices=[("brand", "I'm a brand / client"), ("model", "I'm a model"), ("portfolio", "Portfolio shoot"), ("other", "Other")],
        default="other",
    )
    message = models.TextField()
    handled = models.BooleanField(default=False)


class PrivateFile(TimeStamped):
    """Generic private attachment (mood boards, reference images, receipts)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    target = GenericForeignKey("content_type", "object_id")
    file = models.FileField(upload_to=RandomName("attachments"), storage=private_storage, max_length=300)
    original_name = models.CharField(max_length=200, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    purpose = models.CharField(max_length=30, default="reference")

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.original_name or str(self.id)
