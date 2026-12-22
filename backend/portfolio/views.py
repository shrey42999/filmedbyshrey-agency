from datetime import date

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from catalog.models import Location
from core.audit import audit
from core.models import PrivateFile, SiteSettings
from core.moderation import find_contact_details
from core.notify import notify, notify_agency
from core.permissions import IsModel
from core.views import SubmitThrottle
from portfolio.models import PortfolioEnquiry, PortfolioPackage, PortfolioPage, ShootCategory
from talent.media import MediaError, inspect_upload
from talent.models import ModelProfile


def package_payload(p):
    return {
        "id": p.id, "number": p.number, "name": p.name, "slug": p.slug, "price_paise": p.price_paise, "currency": p.currency,
        "edited_photos": p.edited_photos, "reels": p.reels, "makeup": p.makeup, "makeup_label": p.get_makeup_display(),
        "dress_jewellery": p.dress_jewellery, "summary": p.summary, "inclusions": p.inclusions, "exclusions": p.exclusions,
        "terms": p.terms, "featured_eligible": p.featured_eligible, "is_highlighted": p.is_highlighted,
        "images": [{"url": i.image.url, "alt": i.alt_text} for i in p.images.all() if i.rights_confirmed],
    }


class PackageListView(APIView):
    permission_classes = []

    def get(self, request):
        qs = PortfolioPackage.objects.filter(is_active=True).prefetch_related("images")
        categories = ShootCategory.objects.filter(is_active=True).prefetch_related("photos")
        return Response({
            "results": [package_payload(p) for p in qs],
            "page": PortfolioPage.objects.values("title", "introduction", "gallery_title", "gallery_intro").first(),
            "categories": [
                {"id": cat.pk, "name": cat.name,
                 "photos": [{"id": photo.pk, "url": photo.image.url, "order": photo.sort_order}
                            for photo in cat.photos.all() if photo.is_active and photo.rights_confirmed]}
                for cat in categories
            ],
            "featured_policy_text": SiteSettings.get().featured_policy_text,
        })


class PackageDetailView(APIView):
    permission_classes = []

    def get(self, request, slug):
        p = get_object_or_404(PortfolioPackage.objects.prefetch_related("images"), slug=slug, is_active=True)
        return Response(package_payload(p))


class PortfolioEnquirySerializer(serializers.Serializer):
    package = serializers.PrimaryKeyRelatedField(queryset=PortfolioPackage.objects.filter(is_active=True))
    preferred_date = serializers.DateField(required=False, allow_null=True)
    alternate_date = serializers.DateField(required=False, allow_null=True)
    city = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(kind="city", is_active=True))
    theme = serializers.ChoiceField(choices=PortfolioEnquiry.THEMES, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    def validate(self, attrs):
        for f in ("preferred_date", "alternate_date"):
            if attrs.get(f) and attrs[f] < date.today():
                raise serializers.ValidationError({f: "Choose a future date."})
        return attrs


def my_portfolio_enquiry_payload(e):
    return {
        "reference": e.reference,
        "package": e.package_snapshot.get("name"),
        "package_number": e.package_snapshot.get("number"),
        "price_paise": e.price_paise_snapshot,
        "final_price_paise": e.final_price_paise,
        "preferred_date": e.preferred_date,
        "alternate_date": e.alternate_date,
        "city": str(e.city),
        "theme": e.get_theme_display() if e.theme else None,
        "notes": e.notes,
        "status": e.status,
        "status_label": e.get_status_display(),
        "scheduled_at": e.scheduled_at,
        "created_at": e.created_at,
        "quotes": [
            {"id": str(q.id), "reference": q.reference, "status": q.status, "total_paise": q.total_paise, "valid_until": q.valid_until,
             "lines": [{"description": ln["description"], "amount_paise": ln["amount_paise"]} for ln in (q.locked_snapshot or {}).get("lines", [])]}
            for q in e.quotes.filter(status__in=("sent", "accepted", "declined", "expired"))
        ],
    }


class MyPortfolioEnquiriesView(APIView):
    permission_classes = [IsModel]
    throttle_classes = []

    def get_throttles(self):
        return [SubmitThrottle()] if self.request.method == "POST" else []

    def get(self, request):
        p = ModelProfile.objects.filter(user=request.user).first()
        qs = PortfolioEnquiry.objects.filter(model=p).select_related("city__parent", "package") if p else []
        return Response([my_portfolio_enquiry_payload(e) for e in qs])

    @transaction.atomic
    def post(self, request):
        profile, _ = ModelProfile.objects.get_or_create(user=request.user)
        if profile.status in (ModelProfile.SUSPENDED, ModelProfile.ARCHIVED):
            return Response({"detail": "Please contact the agency."}, status=403)
        s = PortfolioEnquirySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if PortfolioEnquiry.objects.filter(model=profile, package=d["package"], status__in=("new", "contacted", "quoted", "awaiting_payment")).exists():
            return Response({"detail": "You already have an open enquiry for this package. Our team will contact you."}, status=400)
        e = PortfolioEnquiry(model=profile, package=d["package"], preferred_date=d.get("preferred_date"), alternate_date=d.get("alternate_date"),
                             city=d["city"], theme=d.get("theme") or "", notes=d.get("notes") or "")
        e.save()
        errors = []
        for f in request.FILES.getlist("references")[:5]:
            try:
                inspect_upload(f, 10)
            except MediaError as ex:
                errors.append(str(ex))
                continue
            pf = PrivateFile(content_type=ContentType.objects.get_for_model(PortfolioEnquiry), object_id=str(e.pk), uploaded_by=request.user, purpose="reference", original_name=f.name[:200])
            pf.file.save(f.name, f, save=False)
            pf.save()
        audit(request.user, "portfolio_enquiry:create", e, changes={"package": e.package_snapshot["name"], "price_paise": e.price_paise_snapshot}, request=request)
        notify_agency("New portfolio shoot enquiry", f"{profile.public_id} requested {e.package_snapshot['name']} ({e.reference}).", f"/staff/portfolio/portfolioenquiry/{e.pk}/change/")
        notify(request.user, "portfolio_enquiry", f"Shoot enquiry received ({e.reference})", SiteSettings.get().portfolio_ack_text, "/model/requests")
        payload = my_portfolio_enquiry_payload(e)
        payload["ack"] = SiteSettings.get().portfolio_ack_text
        payload["attachment_errors"] = errors
        if find_contact_details(e.notes):
            payload["notice"] = "Tip: there's no need to include contact details in notes — the agency already has them."
        return Response(payload, status=201)
