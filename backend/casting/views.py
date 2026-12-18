from datetime import date

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from casting import services
from casting.models import Booking, CampaignEnquiry, Contract, EnquiryModel, Quote, Shortlist
from casting.tasks import queue_enquiry_alert
from catalog.models import Language, Location, WorkCategory
from core.audit import audit
from core.files import serve_private
from core.models import PrivateFile, SiteSettings
from core.notify import notify, notify_agency
from core.permissions import IsClient, IsModel
from core.views import SubmitThrottle
from talent.models import ModelProfile
from talent.serializers import talent_card
from talent.views import public_queryset


# ---------- shortlist --------------------------------------------------------

class ShortlistView(APIView):
    permission_classes = [IsClient]

    def get(self, request):
        site = SiteSettings.get()
        ids = list(request.user.shortlist.values_list("model_id", flat=True))
        visible = {p.pk: p for p in public_queryset().filter(pk__in=ids)}
        out = []
        for s in request.user.shortlist.all():
            p = visible.get(s.model_id)
            if p:
                out.append({**talent_card(p, site), "note": s.note, "available": True})
            else:
                out.append({"public_id": s.model.public_id, "available": False, "note": s.note})
        return Response(out)

    def post(self, request):
        pid = (request.data.get("public_id") or "").strip()
        p = ModelProfile.objects.publicly_visible().filter(public_id__iexact=pid).first()
        if not p:
            return Response({"detail": "This profile isn't available."}, status=404)
        Shortlist.objects.get_or_create(user=request.user, model=p, defaults={"note": (request.data.get("note") or "")[:200]})
        return Response({"ok": True, "count": request.user.shortlist.count()}, status=201)


class ShortlistItemView(APIView):
    permission_classes = [IsClient]

    def delete(self, request, public_id):
        Shortlist.objects.filter(user=request.user, model__public_id__iexact=public_id).delete()
        return Response(status=204)


# ---------- campaign enquiries ----------------------------------------------

class EnquirySerializer(serializers.Serializer):
    model_ids = serializers.ListField(child=serializers.CharField(max_length=12), required=False, default=list, max_length=30)
    title = serializers.CharField(max_length=160)
    project_type = serializers.ChoiceField(choices=CampaignEnquiry.PROJECT_TYPES)
    brief = serializers.CharField(max_length=5000)
    date_from = serializers.DateField(required=False, allow_null=True)
    date_to = serializers.DateField(required=False, allow_null=True)
    dates_tbd = serializers.BooleanField(default=False)
    duration = serializers.CharField(max_length=120, required=False, allow_blank=True)
    working_hours = serializers.CharField(max_length=120, required=False, allow_blank=True)
    duration_tbd = serializers.BooleanField(default=False)
    state = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(kind="state", is_active=True))
    city = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(kind="city", is_active=True), required=False, allow_null=True)
    area = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(kind="area", is_active=True), required=False, allow_null=True)
    venue = serializers.CharField(max_length=200, required=False, allow_blank=True)
    number_of_models = serializers.IntegerField(min_value=1, max_value=500)
    gender_requirement = serializers.CharField(max_length=60, required=False, allow_blank=True)
    age_min = serializers.IntegerField(min_value=18, max_value=100, required=False, allow_null=True)
    age_max = serializers.IntegerField(min_value=18, max_value=100, required=False, allow_null=True)
    language_ids = serializers.PrimaryKeyRelatedField(queryset=Language.objects.filter(is_active=True), many=True, required=False)
    category_ids = serializers.PrimaryKeyRelatedField(queryset=WorkCategory.objects.filter(is_active=True), many=True, required=False)
    min_followers = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    other_requirements = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    budget_type = serializers.ChoiceField(choices=CampaignEnquiry.BUDGET_TYPES)
    budget = serializers.IntegerField(min_value=0, max_value=10_000_000_000, required=False, allow_null=True, help_text="Rupees")
    usage_channels = serializers.CharField(max_length=300, required=False, allow_blank=True)
    paid_usage = serializers.BooleanField(default=False)
    usage_territory = serializers.CharField(max_length=120, required=False, allow_blank=True)
    usage_duration = serializers.CharField(max_length=120, required=False, allow_blank=True)
    exclusivity = serializers.CharField(max_length=200, required=False, allow_blank=True)
    logistics_travel = serializers.CharField(max_length=200, required=False, allow_blank=True)
    logistics_accommodation = serializers.CharField(max_length=200, required=False, allow_blank=True)
    logistics_makeup = serializers.CharField(max_length=200, required=False, allow_blank=True)
    logistics_costumes = serializers.CharField(max_length=200, required=False, allow_blank=True)
    logistics_overtime = serializers.CharField(max_length=200, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=3000, required=False, allow_blank=True)
    contact_name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    contact_phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    consent = serializers.BooleanField()

    def validate(self, a):
        if not a.get("consent"):
            raise serializers.ValidationError({"consent": "Please acknowledge the agency-managed booking process."})
        if not a.get("dates_tbd") and not a.get("date_from"):
            raise serializers.ValidationError({"date_from": "Add a shoot date or mark it TBD."})
        if a.get("date_from") and a["date_from"] < date.today():
            raise serializers.ValidationError({"date_from": "Choose a future date."})
        if a.get("date_from") and a.get("date_to") and a["date_to"] < a["date_from"]:
            raise serializers.ValidationError({"date_to": "End date must be on or after the start date."})
        if not a.get("duration_tbd") and not a.get("duration"):
            raise serializers.ValidationError({"duration": "Add the shoot duration or mark it TBD."})
        if a.get("city") and a["city"].parent_id != a["state"].pk:
            raise serializers.ValidationError({"city": "Choose a city in the selected state."})
        if a.get("area") and (not a.get("city") or a["area"].parent_id != a["city"].pk):
            raise serializers.ValidationError({"area": "Choose an area in the selected city."})
        if a.get("age_min") and a.get("age_max") and a["age_max"] < a["age_min"]:
            raise serializers.ValidationError({"age_max": "Maximum age must be at least the minimum."})
        if a["budget_type"] != "quote" and not a.get("budget"):
            raise serializers.ValidationError({"budget": "Enter a budget or choose 'Request a quotation'."})
        return a


def client_enquiry_payload(e, detail=False):
    data = {
        "reference": e.reference,
        "title": e.title,
        "project_type": e.get_project_type_display(),
        "status": e.client_status,
        "created_at": e.created_at,
        "date_from": e.date_from,
        "date_to": e.date_to,
        "dates_tbd": e.dates_tbd,
        "location": ", ".join(str(x.name) for x in (e.area, e.city, e.state) if x),
        "number_of_models": e.number_of_models,
        "models": [em.model.public_id for em in e.models.all() if em.status in ("requested", "selected")],
    }
    if not detail:
        return data
    data.update(
        {
            "brief": e.brief,
            "duration": e.duration,
            "working_hours": e.working_hours,
            "budget_type": e.get_budget_type_display(),
            "budget_paise": e.budget_paise,
            "usage_channels": e.usage_channels,
            "notes": e.notes,
            # Agency-suggested talent is shown once selected for the client.
            "selected_models": [em.model.public_id for em in e.models.all() if em.status == "selected"],
            "quotes": [
                {
                    "id": str(q.id), "reference": q.reference, "status": q.status, "valid_until": q.valid_until,
                    "sent_at": q.sent_at, "message": (q.locked_snapshot or {}).get("message_to_client"),
                    "terms": (q.locked_snapshot or {}).get("terms"),
                    "subtotal_paise": (q.locked_snapshot or {}).get("subtotal_paise"),
                    "tax_paise": (q.locked_snapshot or {}).get("tax_paise"),
                    "total_paise": (q.locked_snapshot or {}).get("total_paise"),
                    # Model payouts / agency margin are never sent to clients.
                    "lines": [{"description": ln["description"], "model": ln["model"], "quantity": ln["quantity"], "unit_price_paise": ln["unit_price_paise"], "amount_paise": ln["amount_paise"]} for ln in (q.locked_snapshot or {}).get("lines", [])],
                }
                for q in e.quotes.exclude(status="draft").order_by("-version")
            ],
            "bookings": [
                {
                    "reference": b.reference, "status": b.get_status_display(), "starts_at": b.starts_at, "ends_at": b.ends_at,
                    "location": b.location_summary, "models": [bm.model.public_id for bm in b.models.all()],
                    "payments": [{"kind": p.get_kind_display(), "amount_paise": p.amount_paise, "status": p.get_status_display(), "paid_at": p.paid_at, "payment_link": p.payment_link if p.status == "pending" else ""} for p in b.payments.all()],
                    "contracts": [{"id": str(c.id), "title": c.title, "status": c.get_status_display(), "download": f"/api/v1/contracts/{c.id}/download"} for c in b.contracts.filter(party_type="client", shared_with_party=True) if c.versions.exists()],
                }
                for b in e.bookings.all()
            ],
        }
    )
    return data


class ClientEnquiriesView(APIView):
    permission_classes = [IsClient]

    def get_throttles(self):
        return [SubmitThrottle()] if self.request.method == "POST" else super().get_throttles()

    def get(self, request):
        qs = CampaignEnquiry.objects.filter(organization=request.user.organization).select_related("state", "city", "area").prefetch_related("models__model")
        return Response([client_enquiry_payload(e) for e in qs])

    @transaction.atomic
    def post(self, request):
        s = EnquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        org = request.user.organization
        wanted = list(dict.fromkeys(x.strip().upper() for x in d.get("model_ids", []) if x.strip()))
        visible = {p.public_id.upper(): p for p in ModelProfile.objects.publicly_visible().filter(public_id__in=wanted)}
        unavailable = [pid for pid in wanted if pid not in visible]
        if unavailable and request.data.get("confirm_without_unavailable") not in (True, "true", "1"):
            return Response({"detail": "Some selected models are no longer available.", "unavailable": unavailable, "code": "models_unavailable"}, status=409)
        e = CampaignEnquiry(
            organization=org, created_by=request.user,
            contact_name=d.get("contact_name") or org.contact_person, contact_email=request.user.email,
            contact_phone=d.get("contact_phone") or org.phone or request.user.phone,
            budget_paise=d["budget"] * 100 if d.get("budget") is not None else None, consent_at=timezone.now(),
            **{k: v for k, v in d.items() if k not in ("model_ids", "language_ids", "category_ids", "budget", "consent", "contact_name", "contact_phone")},
        )
        e.save()
        e.languages.set(d.get("language_ids", []))
        e.categories.set(d.get("category_ids", []))
        for p in visible.values():
            EnquiryModel.objects.create(enquiry=e, model=p, status="requested")
        for f in request.FILES.getlist("references")[:8]:
            if f.size > 15 * 1024 * 1024 or not f.name.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".pdf")):
                continue
            pf = PrivateFile(content_type=ContentType.objects.get_for_model(CampaignEnquiry), object_id=str(e.pk), uploaded_by=request.user, purpose="moodboard", original_name=f.name[:200])
            pf.file.save(f.name, f, save=False)
            pf.save()
        audit(request.user, "campaign_enquiry:create", e, changes={"models": list(visible)}, request=request)
        notify_agency("New brand enquiry", f"{org.name}: {e.title} ({e.reference}), {len(visible)} model(s) selected.", f"/staff/casting/campaignenquiry/{e.pk}/change/")
        queue_enquiry_alert(e.pk)
        ack = SiteSettings.get().enquiry_ack_text
        notify(request.user, "enquiry_ack", f"Enquiry received ({e.reference})", ack, f"/brand/enquiries/{e.reference}")
        payload = client_enquiry_payload(e, detail=True)
        payload.update({"ack": ack, "unavailable": unavailable})
        return Response(payload, status=201)


class ClientEnquiryDetailView(APIView):
    permission_classes = [IsClient]

    def get(self, request, reference):
        e = get_object_or_404(
            CampaignEnquiry.objects.select_related("state", "city", "area").prefetch_related("models__model", "bookings__models__model", "bookings__payments"),
            reference=reference, organization=request.user.organization,
        )
        return Response(client_enquiry_payload(e, detail=True))


class QuoteRespondView(APIView):
    """Client accepts/declines their own current quotation; model does the same for a shoot quote."""

    def post(self, request, quote_id, action):
        u = request.user
        if not u.is_authenticated:
            return Response(status=401)
        q = get_object_or_404(Quote.objects.select_related("campaign_enquiry", "portfolio_enquiry__model"), pk=quote_id)
        if q.campaign_enquiry_id:
            ok = IsClient().has_permission(request, self) and q.campaign_enquiry.organization_id == u.organization.pk
        else:
            ok = u.role == "model" and q.portfolio_enquiry.model.user_id == u.pk
        if not ok:
            raise Http404
        if action not in ("accept", "decline"):
            raise Http404
        q = services.respond_to_quote(q, u, accept=(action == "accept"), reason=request.data.get("reason", ""), request=request)
        return Response({"reference": q.reference, "status": q.status})


class ContractDownloadView(APIView):
    def get(self, request, contract_id):
        c = get_object_or_404(Contract.objects.select_related("booking__campaign_enquiry", "model"), pk=contract_id)
        if not services.user_can_access_contract(request.user, c):
            raise Http404
        v = c.current_version
        if not v:
            raise Http404
        audit(request.user, "contract:download", c, request=request)
        return serve_private(v.file.storage, v.file.name, download_name=f"{c.title[:60]}-v{v.version}{v.file.name[v.file.name.rfind('.'):]}", inline=False)


class MyBookingsView(APIView):
    """Model's own confirmed bookings: schedule and general location only (no client contacts)."""

    permission_classes = [IsModel]

    def get(self, request):
        p = ModelProfile.objects.filter(user=request.user).first()
        if not p:
            return Response([])
        qs = Booking.objects.filter(Q(models__model=p) | Q(portfolio_enquiry__model=p)).exclude(status="tentative").select_related("campaign_enquiry", "portfolio_enquiry").distinct()
        out = []
        for b in qs:
            out.append({
                "reference": b.reference, "status": b.get_status_display(), "starts_at": b.starts_at, "ends_at": b.ends_at,
                "location": b.location_summary,
                "project": b.campaign_enquiry.title if b.campaign_enquiry_id else f"Portfolio shoot ({b.portfolio_enquiry.package_snapshot.get('name')})",
                "contracts": [{"id": str(c.id), "title": c.title, "status": c.get_status_display(), "download": f"/api/v1/contracts/{c.id}/download"} for c in b.contracts.filter(party_type="model", model=p, shared_with_party=True) if c.versions.exists()],
            })
        return Response(out)
