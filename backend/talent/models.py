import uuid
from datetime import date

from django.conf import settings
from django.dispatch import receiver
from django.db import models
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from core.models import TimeStamped
from core.storage import RandomName, private_storage, public_storage


class ModelProfileQuerySet(models.QuerySet):
    def publicly_visible(self):
        """The ONLY gate for the directory/detail APIs: approved, active, visible."""
        return self.filter(status=ModelProfile.APPROVED, user__is_active=True, user__deletion_requested_at__isnull=True)

    def with_badges(self):
        now = timezone.now()
        active = ModelBadge.objects.filter(model=OuterRef("pk"), is_active=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )
        return self.annotate(
            is_verified=Exists(active.filter(badge_type=ModelBadge.VERIFIED)),
            is_featured=Exists(active.filter(badge_type=ModelBadge.FEATURED)),
        )


class ModelProfile(TimeStamped):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    UNDER_REVIEW = "under_review"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"
    HIDDEN = "hidden"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"
    STATUSES = [
        (DRAFT, "Draft"),
        (SUBMITTED, "Submitted"),
        (UNDER_REVIEW, "Under review"),
        (APPROVED, "Approved (live)"),
        (CHANGES_REQUESTED, "Changes requested"),
        (REJECTED, "Rejected"),
        (HIDDEN, "Hidden"),
        (SUSPENDED, "Suspended"),
        (ARCHIVED, "Archived"),
    ]
    TRANSITIONS = {
        DRAFT: {SUBMITTED, ARCHIVED},
        SUBMITTED: {UNDER_REVIEW, APPROVED, CHANGES_REQUESTED, REJECTED, DRAFT},
        UNDER_REVIEW: {APPROVED, CHANGES_REQUESTED, REJECTED},
        CHANGES_REQUESTED: {SUBMITTED, DRAFT, ARCHIVED},
        REJECTED: {SUBMITTED, ARCHIVED},
        APPROVED: {HIDDEN, SUSPENDED, ARCHIVED, CHANGES_REQUESTED},
        HIDDEN: {APPROVED, SUBMITTED, SUSPENDED, ARCHIVED},
        SUSPENDED: {APPROVED, HIDDEN, ARCHIVED},
        ARCHIVED: {DRAFT},
    }

    GENDERS = [
        ("female", "Female"),
        ("male", "Male"),
        ("non_binary", "Non-binary"),
        ("self_described", "Self-described"),
        ("prefer_not", "Prefer not to say"),
    ]
    TRAVEL = [
        ("local", "Local only"),
        ("selected", "Selected cities"),
        ("state", "Anywhere in my state(s)"),
        ("pan_india", "Pan India"),
    ]
    EXPERIENCE = [("fresher", "Fresher"), ("experienced", "Experienced")]
    APPEARANCE = [
        ("", "Not specified"),
        ("fair", "Fair"),
        ("wheatish", "Wheatish"),
        ("medium", "Medium"),
        ("dusky", "Dusky"),
        ("dark", "Dark"),
        ("prefer_not", "Prefer not to say"),
    ]
    # Fields whose changes on a live profile must be reviewed before publishing.
    MATERIAL_FIELDS = [
        "display_name", "gender", "gender_description", "home_state_id", "home_city_id", "home_area_id", "current_state_id", "current_city_id", "current_area",
        "travel_preference", "experience_level", "experience_years", "experience_notes", "height_cm",
        "measurements", "show_measurements", "appearance", "show_appearance", "bio", "skills",
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="model_profile")
    public_id = models.CharField(max_length=12, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=STATUSES, default=DRAFT, db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)

    # Client-facing (subject to policy)
    display_name = models.CharField(max_length=40, blank=True)
    gender = models.CharField(max_length=16, choices=GENDERS, blank=True)
    gender_description = models.CharField(max_length=40, blank=True)
    current_state = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+", limit_choices_to={"kind": "state"})
    current_city = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+", limit_choices_to={"kind": "city"})
    current_area = models.CharField(max_length=100, blank=True, help_text="Neighbourhood or locality only. Do not enter a street address.")
    home_state = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    home_city = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    home_area = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    travel_preference = models.CharField(max_length=12, choices=TRAVEL, default="local")
    experience_level = models.CharField(max_length=12, choices=EXPERIENCE, blank=True)
    experience_years = models.PositiveSmallIntegerField(null=True, blank=True)
    experience_notes = models.TextField(blank=True, max_length=1000)
    height_cm = models.PositiveSmallIntegerField(null=True, blank=True)
    measurements = models.CharField(max_length=60, blank=True, help_text="e.g. 32-26-35 in")
    show_measurements = models.BooleanField(default=False)
    appearance = models.CharField(max_length=12, choices=APPEARANCE, blank=True)
    show_appearance = models.BooleanField(default=False)
    bio = models.TextField(blank=True, max_length=1200)
    skills = models.CharField(max_length=300, blank=True)
    availability_notes = models.CharField(max_length=300, blank=True)
    available_from = models.DateField(null=True, blank=True)

    # Private
    legal_name = models.CharField(max_length=120, blank=True)
    date_of_birth = models.DateField(null=True, blank=True, db_index=True)
    session_rate_paise = models.PositiveBigIntegerField(null=True, blank=True, verbose_name="session rate (paise)", help_text="Paise: ₹25,000 = 2500000")
    session_hours = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Hours per session")
    additional_rates = models.JSONField(default=list, blank=True, help_text='[{"unit": "half_day", "amount_paise": 0}]')
    instagram_handle = models.CharField(max_length=60, blank=True)
    instagram_url = models.URLField(blank=True)
    followers_reported = models.PositiveIntegerField(null=True, blank=True)
    publish_consent_at = models.DateTimeField(null=True, blank=True)

    # Approved follower count (only this is client-facing). NULL = unknown.
    instagram_followers = models.PositiveIntegerField(null=True, blank=True, db_index=True)
    FOLLOWER_STATUS = [("unverified", "Self-reported, not yet reviewed"), ("self_reported", "Self-reported, reviewed"), ("agency_checked", "Agency checked")]
    followers_status = models.CharField(max_length=16, choices=FOLLOWER_STATUS, default="unverified")
    followers_checked_at = models.DateTimeField(null=True, blank=True)

    pending_changes = models.JSONField(default=dict, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True, db_index=True)
    review_message = models.TextField(blank=True, help_text="Shown to the model when changes are requested")

    objects = ModelProfileQuerySet.as_manager()

    class Meta:
        ordering = ["-approved_at", "-created_at"]
        indexes = [models.Index(fields=["status", "approved_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(height_cm__isnull=True) | Q(height_cm__gte=90, height_cm__lte=230), name="height_range"),
        ]

    def __str__(self):
        return f"{self.public_id} {self.display_name}".strip()

    def save(self, *args, **kwargs):
        if not self.public_id:
            from django.db import connection

            with connection.cursor() as c:
                c.execute("SELECT nextval('talent_model_public_seq')")
                n = c.fetchone()[0]
            self.public_id = f"MD-{n}"
        super().save(*args, **kwargs)

    @property
    def age(self):
        if not self.date_of_birth:
            return None
        t = date.today()
        b = self.date_of_birth
        return t.year - b.year - ((t.month, t.day) < (b.month, b.day))

    def public_name(self, site=None):
        from core.models import SiteSettings

        site = site or SiteSettings.get()
        if site.display_name_mode == SiteSettings.DISPLAY_ID or not self.display_name:
            return f"Model {self.public_id}"
        return self.display_name

    @property
    def is_live(self):
        return self.status == self.APPROVED and self.user.is_active


class ModelWorkLocation(models.Model):
    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="work_locations")
    location = models.ForeignKey("catalog.Location", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["model", "location"], name="unique_work_location")]
        indexes = [models.Index(fields=["location", "model"])]


class ModelLanguage(models.Model):
    PROFICIENCY = [("", "—"), ("basic", "Basic"), ("conversational", "Conversational"), ("fluent", "Fluent"), ("native", "Native")]
    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="languages")
    language = models.ForeignKey("catalog.Language", on_delete=models.PROTECT, related_name="+")
    proficiency = models.CharField(max_length=16, choices=PROFICIENCY, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["model", "language"], name="unique_model_language")]
        indexes = [models.Index(fields=["language", "model"])]


class ModelCategory(models.Model):
    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="categories")
    category = models.ForeignKey("catalog.WorkCategory", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["model", "category"], name="unique_model_category")]
        indexes = [models.Index(fields=["category", "model"])]


class ProfileMedia(TimeStamped):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    STATES = [(PENDING, "Pending review"), (APPROVED, "Approved"), (REJECTED, "Rejected")]
    KINDS = [("headshot", "Headshot"), ("full_length", "Full length"), ("look", "Additional look"), ("portfolio_shoot", "Filmed by Shrey shoot")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="media")
    original = models.ImageField(storage=private_storage, upload_to=RandomName("originals"), max_length=300)
    private_derivative = models.ImageField(storage=private_storage, upload_to=RandomName("derivatives"), max_length=300, blank=True)
    private_thumb = models.ImageField(storage=private_storage, upload_to=RandomName("derivatives"), max_length=300, blank=True)
    public_image = models.ImageField(storage=public_storage, upload_to=RandomName("m"), max_length=300, blank=True)
    public_thumb = models.ImageField(storage=public_storage, upload_to=RandomName("m"), max_length=300, blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    kind = models.CharField(max_length=16, choices=KINDS, default="look")
    order = models.PositiveIntegerField(default=0)
    is_cover = models.BooleanField(default=False)
    moderation_state = models.CharField(max_length=10, choices=STATES, default=PENDING, db_index=True)
    rejection_reason = models.CharField(max_length=200, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    uploaded_by_staff = models.BooleanField(default=False)
    consent_confirmed = models.BooleanField(default=False)

    class Meta:
        ordering = ["order", "created_at"]
        verbose_name_plural = "profile media"

    def __str__(self):
        return f"{self.model.public_id} photo {self.order}"


class ModelBadge(TimeStamped):
    VERIFIED = "verified"
    FEATURED = "featured"
    TYPES = [(VERIFIED, "Verified (blue check)"), (FEATURED, "Featured (gold star)")]
    SOURCES = [
        ("portfolio_shoot", "Filmed by Shrey portfolio shoot"),
        ("previous_shoot", "Previous Filmed by Shrey shoot (manual recognition)"),
        ("identity_check", "Identity / profile verification"),
        ("other", "Other (explain in reason)"),
    ]

    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="badges")
    badge_type = models.CharField(max_length=10, choices=TYPES)
    source = models.CharField(max_length=20, choices=SOURCES)
    reason = models.TextField()
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Blank = no expiry")
    is_active = models.BooleanField(default=True)
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    portfolio_enquiry = models.ForeignKey("portfolio.PortfolioEnquiry", null=True, blank=True, on_delete=models.SET_NULL, related_name="badges")
    expiry_reminder_sent = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["badge_type", "is_active", "expires_at"])]

    def __str__(self):
        return f"{self.get_badge_type_display()} – {self.model.public_id}"

    @property
    def currently_active(self):
        return self.is_active and (self.expires_at is None or self.expires_at > timezone.now())


class ProfileReview(models.Model):
    DECISIONS = [
        ("approved", "Approved"),
        ("changes_requested", "Changes requested"),
        ("rejected", "Rejected"),
        ("changes_applied", "Pending edits published"),
        ("changes_discarded", "Pending edits discarded"),
    ]
    model = models.ForeignKey(ModelProfile, on_delete=models.CASCADE, related_name="reviews")
    decision = models.CharField(max_length=20, choices=DECISIONS)
    message_to_model = models.TextField(blank=True)
    internal_notes = models.TextField(blank=True)
    snapshot = models.JSONField(default=dict, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class IntroVideo(TimeStamped):
    STATES = [(s, s.capitalize()) for s in ("processing", "pending", "approved", "rejected", "failed")]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    model = models.OneToOneField(ModelProfile, related_name="intro_video", on_delete=models.CASCADE)
    file = models.FileField(storage=private_storage, upload_to=RandomName("intro"), blank=True)
    state = models.CharField(max_length=16, choices=STATES, default="processing", db_index=True)

    def __str__(self):
        return f"{self.model.public_id} intro"


@receiver(models.signals.post_delete, sender=IntroVideo)
def delete_intro_file(sender, instance, **kwargs):
    if instance.file:
        from django.db import transaction
        transaction.on_commit(lambda: instance.file.delete(save=False), robust=True)
