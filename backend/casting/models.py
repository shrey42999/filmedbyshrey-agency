import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q, Sum

from core.models import TimeStamped
from core.refs import make_ref
from core.storage import RandomName, private_storage

STAFF = {"is_staff": True}


class Shortlist(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shortlist")
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.CASCADE, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "model"], name="unique_shortlist")]


class CampaignEnquiry(TimeStamped):
    STATUSES = [
        ("new", "New"), ("assigned", "Assigned"), ("contacted", "Contacted"),
        ("checking_availability", "Checking availability"), ("negotiating", "Negotiating"), ("quoted", "Quoted"),
        ("awaiting_payment", "Awaiting payment"), ("confirmed", "Confirmed"), ("in_progress", "In progress"),
        ("completed", "Completed"), ("closed", "Closed"), ("on_hold", "On hold"), ("lost", "Lost"),
        ("rejected", "Rejected"), ("cancelled", "Cancelled"),
    ]
    _OUT = {"on_hold", "lost", "rejected", "cancelled"}
    TRANSITIONS = {
        "new": {"assigned", "contacted"} | _OUT,
        "assigned": {"contacted", "checking_availability"} | _OUT,
        "contacted": {"checking_availability", "negotiating", "quoted"} | _OUT,
        "checking_availability": {"negotiating", "quoted", "contacted"} | _OUT,
        "negotiating": {"quoted", "checking_availability"} | _OUT,
        "quoted": {"awaiting_payment", "negotiating", "confirmed"} | _OUT,
        "awaiting_payment": {"confirmed", "quoted"} | _OUT,
        "confirmed": {"in_progress", "cancelled", "on_hold"},
        "in_progress": {"completed", "cancelled", "on_hold"},
        "completed": {"closed"},
        "closed": set(),
        "on_hold": {"assigned", "contacted", "checking_availability", "negotiating", "quoted", "confirmed", "lost", "cancelled"},
        "lost": {"new"},
        "rejected": {"new"},
        "cancelled": {"new"},
    }
    # Status label shown to clients (internal stages are collapsed).
    CLIENT_STATUS = {
        "new": "Received", "assigned": "Under review", "contacted": "In discussion",
        "checking_availability": "Checking availability", "negotiating": "In discussion", "quoted": "Quotation sent",
        "awaiting_payment": "Awaiting payment", "confirmed": "Confirmed", "in_progress": "In progress",
        "completed": "Completed", "closed": "Closed", "on_hold": "On hold", "lost": "Closed",
        "rejected": "Closed", "cancelled": "Cancelled",
    }
    PROJECT_TYPES = [
        ("print", "Print / catalogue"), ("ecommerce", "E-commerce"), ("tvc", "TV / digital commercial"),
        ("fashion", "Fashion shoot"), ("runway", "Runway / show"), ("event", "Event"), ("ugc", "UGC / social content"),
        ("influencer", "Influencer campaign"), ("film", "Film / web series"), ("other", "Other"),
    ]
    BUDGET_TYPES = [("total", "Total budget"), ("per_model", "Per model"), ("quote", "Request a quotation")]
    PRIORITY = [("low", "Low"), ("normal", "Normal"), ("high", "High")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=16, unique=True, editable=False)
    organization = models.ForeignKey("accounts.Organization", on_delete=models.PROTECT, related_name="enquiries")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    contact_name = models.CharField(max_length=120)
    contact_email = models.EmailField()
    contact_phone = models.CharField(max_length=20)

    title = models.CharField(max_length=160)
    project_type = models.CharField(max_length=12, choices=PROJECT_TYPES)
    brief = models.TextField(max_length=5000)
    date_from = models.DateField(null=True, blank=True)
    date_to = models.DateField(null=True, blank=True)
    dates_tbd = models.BooleanField(default=False)
    duration = models.CharField(max_length=120, blank=True, help_text="e.g. 1 day, 8 hours")
    working_hours = models.CharField(max_length=120, blank=True)
    duration_tbd = models.BooleanField(default=False)
    state = models.ForeignKey("catalog.Location", on_delete=models.PROTECT, related_name="+")
    city = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    area = models.ForeignKey("catalog.Location", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    venue = models.CharField(max_length=200, blank=True, help_text="Private; staff only")
    number_of_models = models.PositiveSmallIntegerField(default=1)
    gender_requirement = models.CharField(max_length=60, blank=True)
    age_min = models.PositiveSmallIntegerField(null=True, blank=True)
    age_max = models.PositiveSmallIntegerField(null=True, blank=True)
    languages = models.ManyToManyField("catalog.Language", blank=True, related_name="+")
    categories = models.ManyToManyField("catalog.WorkCategory", blank=True, related_name="+")
    min_followers = models.PositiveIntegerField(null=True, blank=True)
    other_requirements = models.TextField(blank=True, max_length=2000)
    budget_type = models.CharField(max_length=10, choices=BUDGET_TYPES, default="quote")
    budget_paise = models.PositiveBigIntegerField(null=True, blank=True, verbose_name="budget (paise)")
    usage_channels = models.CharField(max_length=300, blank=True)
    paid_usage = models.BooleanField(default=False)
    usage_territory = models.CharField(max_length=120, blank=True)
    usage_duration = models.CharField(max_length=120, blank=True)
    exclusivity = models.CharField(max_length=200, blank=True)
    logistics_travel = models.CharField(max_length=200, blank=True)
    logistics_accommodation = models.CharField(max_length=200, blank=True)
    logistics_makeup = models.CharField(max_length=200, blank=True)
    logistics_costumes = models.CharField(max_length=200, blank=True)
    logistics_overtime = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True, max_length=3000)
    consent_at = models.DateTimeField()

    status = models.CharField(max_length=24, choices=STATUSES, default="new", db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_enquiries", limit_choices_to=STAFF)
    priority = models.CharField(max_length=8, choices=PRIORITY, default="normal")
    follow_up_date = models.DateField(null=True, blank=True, db_index=True)
    source = models.CharField(max_length=30, default="website")
    outcome_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "campaign enquiries"
        indexes = [models.Index(fields=["status", "assigned_to"])]
        constraints = [
            models.CheckConstraint(condition=Q(number_of_models__gte=1), name="ce_models_positive"),
            models.CheckConstraint(condition=Q(date_to__isnull=True) | Q(date_from__isnull=True) | Q(date_to__gte=F("date_from")), name="ce_date_range"),
            models.CheckConstraint(condition=Q(age_max__isnull=True) | Q(age_min__isnull=True) | Q(age_max__gte=F("age_min")), name="ce_age_range"),
        ]

    def __str__(self):
        return f"{self.reference} {self.title}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = make_ref("CE")
        super().save(*args, **kwargs)

    @property
    def client_status(self):
        return self.CLIENT_STATUS.get(self.status, self.status)


class EnquiryModel(models.Model):
    STATUSES = [
        ("requested", "Requested by client"), ("suggested", "Suggested by agency"), ("contacted", "Contacted"),
        ("available", "Available"), ("interested", "Interested"), ("declined", "Declined"),
        ("unavailable", "Unavailable"), ("selected", "Selected"),
    ]
    enquiry = models.ForeignKey(CampaignEnquiry, on_delete=models.CASCADE, related_name="models")
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.PROTECT, related_name="campaign_links")
    status = models.CharField(max_length=12, choices=STATUSES, default="requested")
    model_consent = models.BooleanField(default=False, help_text="Model agreed to be proposed/booked")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["enquiry", "model"], name="unique_enquiry_model")]

    def __str__(self):
        return f"{self.enquiry.reference} / {self.model.public_id}"


class Quote(TimeStamped):
    STATUSES = [("draft", "Draft"), ("sent", "Sent"), ("accepted", "Accepted"), ("declined", "Declined"), ("expired", "Expired"), ("superseded", "Superseded")]
    TRANSITIONS = {
        "draft": {"sent", "superseded"},
        "sent": {"accepted", "declined", "expired", "superseded"},
        "accepted": set(),
        "declined": {"superseded"},
        "expired": {"superseded"},
        "superseded": set(),
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=20, unique=True, editable=False)
    campaign_enquiry = models.ForeignKey(CampaignEnquiry, null=True, blank=True, on_delete=models.PROTECT, related_name="quotes")
    portfolio_enquiry = models.ForeignKey("portfolio.PortfolioEnquiry", null=True, blank=True, on_delete=models.PROTECT, related_name="quotes")
    version = models.PositiveSmallIntegerField(default=1, editable=False)
    status = models.CharField(max_length=12, choices=STATUSES, default="draft", db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="INR", editable=False)
    subtotal_paise = models.BigIntegerField(default=0, editable=False)
    tax_paise = models.PositiveBigIntegerField(default=0, verbose_name="tax (paise)", help_text="Tax / GST as applicable (policy TBD). Paise: ₹100 = 10000")
    total_paise = models.BigIntegerField(default=0, editable=False)
    valid_until = models.DateField(null=True, blank=True)
    message_to_client = models.TextField(blank=True)
    terms = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decline_reason = models.CharField(max_length=300, blank=True)
    locked_snapshot = models.JSONField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(campaign_enquiry__isnull=False) & Q(portfolio_enquiry__isnull=True))
                | (Q(campaign_enquiry__isnull=True) & Q(portfolio_enquiry__isnull=False)),
                name="quote_exactly_one_parent",
            )
        ]

    def __str__(self):
        return f"{self.reference} v{self.version}"

    @property
    def parent(self):
        return self.campaign_enquiry or self.portfolio_enquiry

    def save(self, *args, **kwargs):
        if not self.reference:
            parent_ref = self.parent.reference if self.parent else "Q"
            prev = Quote.objects.filter(campaign_enquiry=self.campaign_enquiry, portfolio_enquiry=self.portfolio_enquiry)
            self.version = (prev.aggregate(m=models.Max("version"))["m"] or 0) + 1
            self.reference = f"{parent_ref}-Q{self.version}"
        super().save(*args, **kwargs)

    def recalculate(self):
        lines = self.lines.all()
        self.subtotal_paise = sum(line.amount_paise for line in lines)
        self.total_paise = self.subtotal_paise + (self.tax_paise or 0)
        Quote.objects.filter(pk=self.pk).update(subtotal_paise=self.subtotal_paise, total_paise=self.total_paise)

    @property
    def is_locked(self):
        return self.status in ("sent", "accepted", "declined", "expired", "superseded")

    def build_snapshot(self):
        return {
            "reference": self.reference, "version": self.version, "currency": self.currency,
            "subtotal_paise": self.subtotal_paise, "tax_paise": self.tax_paise, "total_paise": self.total_paise,
            "valid_until": self.valid_until.isoformat() if self.valid_until else None,
            "terms": self.terms, "message_to_client": self.message_to_client,
            "lines": [
                {
                    "description": line.description, "line_type": line.line_type,
                    "model": line.model.public_id if line.model_id else None, "quantity": line.quantity,
                    "unit_price_paise": line.unit_price_paise, "amount_paise": line.amount_paise,
                    "model_payout_paise": line.model_payout_paise,
                }
                for line in self.lines.all()
            ],
        }


class QuoteLine(models.Model):
    TYPES = [
        ("model_fee", "Model fee"), ("agency_fee", "Agency fee / commission"), ("package", "Portfolio package"),
        ("travel", "Travel"), ("styling", "Styling / makeup"), ("usage", "Usage rights"), ("overtime", "Overtime"),
        ("discount", "Discount"), ("other", "Other"),
    ]
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    line_type = models.CharField(max_length=12, choices=TYPES)
    description = models.CharField(max_length=200)
    model = models.ForeignKey("talent.ModelProfile", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveSmallIntegerField(default=1)
    unit_price_paise = models.BigIntegerField(verbose_name="unit price (paise)", help_text="Paise (₹1 = 100). Negative for discounts")
    model_payout_paise = models.PositiveBigIntegerField(null=True, blank=True, verbose_name="model payout (paise)", help_text="Confidential: agreed model payout for this line")
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(line_type="discount") | Q(unit_price_paise__gte=0), name="line_non_negative_unless_discount"),
        ]

    @property
    def amount_paise(self):
        return self.quantity * self.unit_price_paise


class Booking(TimeStamped):
    STATUSES = [("tentative", "Tentative"), ("confirmed", "Confirmed"), ("in_progress", "In progress"), ("completed", "Completed"), ("cancelled", "Cancelled"), ("disputed", "Disputed")]
    TRANSITIONS = {
        "tentative": {"confirmed", "cancelled"},
        "confirmed": {"in_progress", "completed", "cancelled", "disputed"},
        "in_progress": {"completed", "cancelled", "disputed"},
        "completed": {"disputed"},
        "cancelled": set(),
        "disputed": {"completed", "cancelled"},
    }
    ACTIVE = ("confirmed", "in_progress")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=16, unique=True, editable=False)
    campaign_enquiry = models.ForeignKey(CampaignEnquiry, null=True, blank=True, on_delete=models.PROTECT, related_name="bookings")
    portfolio_enquiry = models.ForeignKey("portfolio.PortfolioEnquiry", null=True, blank=True, on_delete=models.PROTECT, related_name="bookings")
    accepted_quote = models.ForeignKey(Quote, null=True, blank=True, on_delete=models.PROTECT, related_name="bookings")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    location_summary = models.CharField(max_length=200, help_text="General location visible to parties")
    venue_private = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=12, choices=STATUSES, default="tentative", db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    conflict_override_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    remaining_settlement_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-starts_at"]
        indexes = [models.Index(fields=["starts_at", "ends_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="booking_valid_range"),
            models.CheckConstraint(
                condition=(Q(campaign_enquiry__isnull=False) & Q(portfolio_enquiry__isnull=True))
                | (Q(campaign_enquiry__isnull=True) & Q(portfolio_enquiry__isnull=False)),
                name="booking_exactly_one_parent",
            ),
        ]

    def __str__(self):
        return self.reference

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = make_ref("BK")
        super().save(*args, **kwargs)

    @property
    def parent(self):
        return self.campaign_enquiry or self.portfolio_enquiry

    def paid_paise(self):
        agg = self.payments.filter(status__in=("paid", "partially_paid"), direction="in").aggregate(s=Sum("amount_paise"))
        refunds = self.payments.filter(direction="out", status="refunded").aggregate(s=Sum("amount_paise"))
        return (agg["s"] or 0) - (refunds["s"] or 0)


class BookingModel(models.Model):
    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="models")
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.PROTECT, related_name="booking_links")
    agreed_payout_paise = models.PositiveBigIntegerField(null=True, blank=True, verbose_name="agreed payout (paise)")
    model_consent = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["booking", "model"], name="unique_booking_model")]

    def __str__(self):
        return f"{self.booking.reference} / {self.model.public_id}"


class Payment(TimeStamped):
    """Money received from (direction=in) or refunded to (direction=out) the client/model buyer."""

    STATUSES = [("pending", "Pending"), ("partially_paid", "Partially paid"), ("paid", "Paid"), ("failed", "Failed"), ("refunded", "Refunded"), ("disputed", "Disputed")]
    TRANSITIONS = {
        "pending": {"partially_paid", "paid", "failed"},
        "partially_paid": {"paid", "refunded", "disputed"},
        "paid": {"refunded", "disputed"},
        "failed": {"pending"},
        "refunded": set(),
        "disputed": {"paid", "refunded"},
    }
    KINDS = [("advance", "Advance"), ("balance", "Balance"), ("full", "Full payment"), ("package", "Portfolio package"), ("refund", "Refund")]
    METHODS = [("upi", "UPI"), ("bank_transfer", "Bank transfer"), ("card", "Card"), ("cash", "Cash"), ("cheque", "Cheque"), ("payment_link", "Payment link"), ("other", "Other")]
    RECON = [("unreconciled", "Unreconciled"), ("reconciled", "Reconciled"), ("mismatch", "Mismatch")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey(Booking, null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    portfolio_enquiry = models.ForeignKey("portfolio.PortfolioEnquiry", null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    direction = models.CharField(max_length=3, choices=[("in", "Received"), ("out", "Refund paid out")], default="in")
    kind = models.CharField(max_length=10, choices=KINDS)
    amount_paise = models.PositiveBigIntegerField(verbose_name="amount (paise)", help_text="Paise: ₹10,000 = 1000000")
    method = models.CharField(max_length=14, choices=METHODS, blank=True)
    payment_reference = models.CharField(max_length=120, blank=True, help_text="UTR / transaction / receipt number")
    paid_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUSES, default="pending", db_index=True)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    reconciliation = models.CharField(max_length=14, choices=RECON, default="unreconciled")
    payment_link = models.URLField(blank=True, help_text="Optional private external payment link")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    verified_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount_paise__gt=0), name="payment_positive"),
            models.CheckConstraint(condition=Q(booking__isnull=False) | Q(portfolio_enquiry__isnull=False), name="payment_has_parent"),
            models.UniqueConstraint(fields=["method", "payment_reference"], condition=~Q(payment_reference=""), name="unique_payment_reference"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()} ₹{self.amount_paise / 100:,.2f} ({self.status})"


class Payout(TimeStamped):
    STATUSES = [("pending", "Pending approval"), ("approved", "Approved"), ("paid", "Paid"), ("cancelled", "Cancelled")]
    TRANSITIONS = {"pending": {"approved", "cancelled"}, "approved": {"paid", "cancelled"}, "paid": set(), "cancelled": set()}

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payouts")
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.PROTECT, related_name="payouts")
    amount_paise = models.PositiveBigIntegerField()
    status = models.CharField(max_length=10, choices=STATUSES, default="pending")
    status_changed_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=14, choices=Payment.METHODS, blank=True)
    reference = models.CharField(max_length=120, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount_paise__gt=0), name="payout_positive")]


class Contract(TimeStamped):
    STATUSES = [("draft", "Draft"), ("sent", "Sent"), ("signed", "Signed"), ("rejected", "Rejected"), ("voided", "Voided")]
    TRANSITIONS = {"draft": {"sent", "voided"}, "sent": {"signed", "rejected", "voided", "draft"}, "signed": {"voided"}, "rejected": {"draft", "voided"}, "voided": set()}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="contracts")
    title = models.CharField(max_length=160)
    party_type = models.CharField(max_length=10, choices=[("client", "Agency ↔ Client"), ("model", "Agency ↔ Model")])
    model = models.ForeignKey("talent.ModelProfile", null=True, blank=True, on_delete=models.PROTECT, related_name="contracts", help_text="Required for model contracts")
    status = models.CharField(max_length=10, choices=STATUSES, default="draft")
    status_changed_at = models.DateTimeField(null=True, blank=True)
    shared_with_party = models.BooleanField(default=False, help_text="Party can download the current version")
    scope_summary = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(party_type="client") | Q(model__isnull=False), name="model_contract_has_model")]

    def __str__(self):
        return self.title

    @property
    def current_version(self):
        return self.versions.order_by("-version").first()


class ContractVersion(models.Model):
    contract = models.ForeignKey(Contract, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveSmallIntegerField(editable=False)
    file = models.FileField(storage=private_storage, upload_to=RandomName("contracts"), max_length=300)
    is_signed_copy = models.BooleanField(default=False)
    notes = models.CharField(max_length=300, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["contract", "version"], name="unique_contract_version")]

    def save(self, *args, **kwargs):
        if not self.version:
            self.version = (ContractVersion.objects.filter(contract=self.contract).aggregate(m=models.Max("version"))["m"] or 0) + 1
        super().save(*args, **kwargs)


class Gig(TimeStamped):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("accounts.Organization", on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    city = models.CharField(max_length=80)
    requirements = models.TextField(max_length=2000)
    budget = models.CharField(max_length=80)
    shoot_date = models.DateField()
    deadline = models.DateField()
    closed = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class GigApplication(TimeStamped):
    gig = models.ForeignKey(Gig, related_name="applications", on_delete=models.CASCADE)
    model = models.ForeignKey("talent.ModelProfile", on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["gig", "model"], name="one_application_per_gig")]

    def __str__(self):
        return f"{self.gig} · {self.model.public_id}"
