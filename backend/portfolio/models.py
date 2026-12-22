import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import TimeStamped
from core.refs import make_ref
from core.storage import RandomName, public_storage, private_storage


class PortfolioPackage(TimeStamped):
    MAKEUP = [("not_included", "Not included"), ("included", "Makeup + makeup space included")]

    number = models.CharField(max_length=4, help_text="Display number, e.g. 01")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=90, unique=True)
    price_paise = models.PositiveBigIntegerField(verbose_name="price (paise)", help_text="Paise: ₹3,000 = 300000")
    currency = models.CharField(max_length=3, default="INR", editable=False)
    edited_photos = models.PositiveSmallIntegerField()
    reels = models.PositiveSmallIntegerField(default=0)
    makeup = models.CharField(max_length=14, choices=MAKEUP, default="not_included")
    dress_jewellery = models.BooleanField(default=False, help_text="Rental dress and jewellery included")
    summary = models.CharField(max_length=200, blank=True)
    inclusions = models.JSONField(default=list, blank=True, help_text="List of strings shown as included")
    exclusions = models.JSONField(default=list, blank=True, help_text="List of strings shown as not included")
    terms = models.TextField(blank=True)
    featured_eligible = models.BooleanField(default=True, help_text="A delivered shoot of this package makes the model eligible for Featured")
    featured_validity_days = models.PositiveIntegerField(null=True, blank=True, help_text="Blank = use site default")
    is_active = models.BooleanField(default=True)
    is_highlighted = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["sort_order", "price_paise"]

    def __str__(self):
        return f"{self.number} {self.name}"

    def save(self, *args, **kwargs):
        if self.pk:
            self.version = (type(self).objects.filter(pk=self.pk).values_list("version", flat=True).first() or 0) + 1
        super().save(*args, **kwargs)

    def snapshot(self):
        return {
            "id": self.pk, "version": self.version, "number": self.number, "name": self.name,
            "price_paise": self.price_paise, "currency": self.currency, "edited_photos": self.edited_photos,
            "reels": self.reels, "makeup": self.makeup, "dress_jewellery": self.dress_jewellery,
            "inclusions": self.inclusions, "exclusions": self.exclusions, "terms": self.terms,
            "featured_eligible": self.featured_eligible,
        }


class PackageImage(models.Model):
    package = models.ForeignKey(PortfolioPackage, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(storage=public_storage, upload_to=RandomName("packages"), max_length=300)
    alt_text = models.CharField(max_length=160, help_text="Describe the photo for screen readers")
    sort_order = models.PositiveIntegerField(default=0)
    rights_confirmed = models.BooleanField(default=False, help_text="Model consent and usage rights confirmed")

    class Meta:
        ordering = ["sort_order"]


class PortfolioEnquiry(TimeStamped):
    STATUSES = [
        ("new", "New"),
        ("contacted", "Contacted"),
        ("quoted", "Quoted"),
        ("awaiting_payment", "Awaiting payment"),
        ("confirmed", "Confirmed"),
        ("shoot_completed", "Shoot completed"),
        ("editing", "Editing"),
        ("delivered", "Delivered"),
        ("closed", "Closed"),
        ("cancelled", "Cancelled"),
    ]
    TRANSITIONS = {
        "new": {"contacted", "quoted", "cancelled"},
        "contacted": {"quoted", "awaiting_payment", "confirmed", "cancelled"},
        "quoted": {"awaiting_payment", "confirmed", "contacted", "cancelled"},
        "awaiting_payment": {"confirmed", "quoted", "cancelled"},
        "confirmed": {"shoot_completed", "cancelled"},
        "shoot_completed": {"editing", "delivered"},
        "editing": {"delivered"},
        "delivered": {"closed"},
        "closed": set(),
        "cancelled": {"new"},
    }
    THEMES = [
        ("", "No preference"), ("western", "Western"), ("traditional", "Traditional"), ("fashion", "Fashion"),
        ("bridal", "Bridal"), ("casual", "Casual / lifestyle"), ("other", "Other"),
    ]
    PRIORITY = [("low", "Low"), ("normal", "Normal"), ("high", "High")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=16, unique=True, editable=False)
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.PROTECT, related_name="portfolio_enquiries")
    package = models.ForeignKey(PortfolioPackage, on_delete=models.PROTECT, related_name="enquiries")
    package_snapshot = models.JSONField(editable=False)
    price_paise_snapshot = models.PositiveBigIntegerField(editable=False)
    preferred_date = models.DateField(null=True, blank=True)
    alternate_date = models.DateField(null=True, blank=True)
    city = models.ForeignKey("catalog.Location", on_delete=models.PROTECT, related_name="+")
    theme = models.CharField(max_length=12, choices=THEMES, blank=True)
    notes = models.TextField(blank=True, max_length=2000)
    status = models.CharField(max_length=20, choices=STATUSES, default="new", db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_portfolio_enquiries", limit_choices_to={"is_staff": True})
    priority = models.CharField(max_length=8, choices=PRIORITY, default="normal")
    follow_up_date = models.DateField(null=True, blank=True, db_index=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    final_price_paise = models.PositiveBigIntegerField(null=True, blank=True, verbose_name="final price (paise)", help_text="Agreed final price if different. Paise: ₹3,000 = 300000")
    eligible_for_featured = models.BooleanField(default=False, help_text="Staff confirms delivered shoot meets featured policy")

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "portfolio enquiries"

    def __str__(self):
        return self.reference

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = make_ref("PS")
        if not self.package_snapshot and self.package_id:
            self.package_snapshot = self.package.snapshot()
            self.price_paise_snapshot = self.package.price_paise
        super().save(*args, **kwargs)


class PortfolioPage(models.Model):
    title = models.CharField(max_length=140)
    introduction = models.TextField(blank=True)
    gallery_title = models.CharField(max_length=100, default="My work")
    gallery_intro = models.TextField(blank=True)

    def __str__(self):
        return self.title


class ShootCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, verbose_name="Show on portfolio")

    class Meta:
        ordering = ["sort_order", "pk"]
        verbose_name_plural = "Shoot categories"

    def __str__(self):
        return self.name


class ShootPhoto(models.Model):
    original = models.FileField(storage=private_storage, upload_to=RandomName("work-originals"), blank=True, editable=False)
    category = models.ForeignKey(ShootCategory, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(storage=public_storage, upload_to=RandomName("work"), max_length=300,
                              help_text="JPEG, PNG or WebP. Use the Portfolio editor for large uploads.")
    caption = models.CharField(max_length=180, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    rights_confirmed = models.BooleanField(help_text="I have permission to publish this photo, including guardian consent for minors.")
    is_active = models.BooleanField(default=True, verbose_name="Show on portfolio")

    class Meta:
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return self.caption or str(self.category)
