"""Staff REST API (active staff, granular permissions). The Django staff portal
uses the same service functions, so behaviour and audit trails are identical."""
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from casting import services as cs
from casting.models import Booking, CampaignEnquiry, Contract, Quote
from core.audit import audit
from core.permissions import IsStaffVerified, StaffPerm, staff_allowed
from core.transitions import transition
from portfolio.models import PortfolioEnquiry, PortfolioPackage
from talent import services as ts
from talent.models import ModelBadge, ModelProfile


def _parent(ref):
    if ref.startswith("CE-"):
        return get_object_or_404(CampaignEnquiry, reference=ref)
    if ref.startswith("PS-"):
        return get_object_or_404(PortfolioEnquiry, reference=ref)
    return get_object_or_404(CampaignEnquiry, reference="__none__")


class DashboardView(APIView):
    permission_classes = [IsStaffVerified]

    def get(self, request):
        from core.workspace import dashboard_counts

        return Response(dashboard_counts(request))


class EnquiryListView(APIView):
    permission_classes = [IsStaffVerified]

    def get(self, request):
        kind = request.query_params.get("type", "campaign")
        status = request.query_params.get("status")
        mine = request.query_params.get("mine") == "1"
        if kind == "portfolio":
            qs = PortfolioEnquiry.objects.select_related("model", "assigned_to")
        else:
            qs = CampaignEnquiry.objects.select_related("organization", "assigned_to")
        meta = qs.model._meta
        if not any(request.user.has_perm(f"{meta.app_label}.{action}_{meta.model_name}") for action in ("view", "change")):
            return Response({"detail": "Enquiry access required."}, status=403)
        if status:
            qs = qs.filter(status=status)
        if mine:
            qs = qs.filter(assigned_to=request.user)
        out = []
        for e in qs[:200]:
            out.append({
                "reference": e.reference, "status": e.status, "assigned_to": e.assigned_to.email if e.assigned_to_id else None,
                "priority": e.priority, "follow_up_date": e.follow_up_date, "created_at": e.created_at,
                "summary": e.title if kind != "portfolio" else f"{e.model.public_id} – {e.package_snapshot.get('name')}",
                "client": e.organization.name if kind != "portfolio" else None,
            })
        return Response(out)


class EnquiryUpdateView(APIView):
    permission_classes = [IsStaffVerified]

    def patch(self, request, reference):
        model = PortfolioEnquiry if reference.startswith("PS-") else CampaignEnquiry
        if not request.user.has_perm(f"{model._meta.app_label}.change_{model._meta.model_name}"):
            return Response({"detail": "Enquiry editing access required."}, status=403)
        e = _parent(reference)
        d = request.data
        if "assigned_to" in d:
            if not staff_allowed(request.user, "enquiries_assign") and str(d["assigned_to"]) != str(request.user.pk):
                return Response({"detail": "Missing permission: enquiries_assign"}, status=403)
            staff = get_object_or_404(User, pk=d["assigned_to"], is_staff=True, is_active=True) if d["assigned_to"] else None
            old = e.assigned_to_id
            e.assigned_to = staff
            e.save(update_fields=["assigned_to", "updated_at"])
            audit(request.user, "enquiry:assign", e, changes={"assigned_to": [str(old) if old else None, str(staff.pk) if staff else None]}, request=request)
            if isinstance(e, CampaignEnquiry) and e.status == "new" and staff:
                transition(e, "assigned", request.user, request=request)
        for f in ("priority", "follow_up_date"):
            if f in d:
                setattr(e, f, parse_date(d[f]) if f == "follow_up_date" and d[f] else d[f] or None)
                e.save(update_fields=[f, "updated_at"])
        if "status" in d:
            transition(e, d["status"], request.user, reason=d.get("reason", ""), request=request)
            if isinstance(e, CampaignEnquiry) and d["status"] in ("lost", "rejected", "cancelled", "on_hold"):
                e.outcome_reason = d.get("reason", "")[:300]
                e.save(update_fields=["outcome_reason"])
        return Response({"reference": e.reference, "status": e.status, "assigned_to": str(e.assigned_to_id) if e.assigned_to_id else None})


class ModelReviewView(APIView):
    permission_classes = [StaffPerm("models_review")]

    def post(self, request, public_id):
        p = get_object_or_404(ModelProfile, public_id__iexact=public_id)
        decision = request.data.get("decision")
        if decision in ("approved", "changes_requested", "rejected"):
            ts.review_profile(p, decision, request.user, message=request.data.get("message", ""), internal_notes=request.data.get("internal_notes", ""),
                              approve_pending_media=bool(request.data.get("approve_pending_media")), request=request)
        elif decision in ("hidden", "suspended", "archived"):
            ts.set_visibility(p, decision, request.user, reason=request.data.get("reason", ""), request=request)
        elif decision == "apply_pending":
            ts.apply_pending_changes(p, request.user, request, message=request.data.get("message", ""))
        elif decision == "discard_pending":
            ts.discard_pending_changes(p, request.user, request.data.get("message", ""), request)
        else:
            return Response({"detail": "Unknown decision"}, status=400)
        p.refresh_from_db()
        return Response({"public_id": p.public_id, "status": p.status})


class ModelBadgesView(APIView):
    permission_classes = [StaffPerm("badges_manage")]

    def post(self, request, public_id):
        p = get_object_or_404(ModelProfile, public_id__iexact=public_id)
        pe = None
        if request.data.get("portfolio_enquiry"):
            pe = get_object_or_404(PortfolioEnquiry, reference=request.data["portfolio_enquiry"])
        exp = parse_datetime(request.data["expires_at"]) if request.data.get("expires_at") else None
        b = ts.grant_badge(p, request.data.get("badge_type"), request.data.get("source"), request.data.get("reason", ""), request.user, expires_at=exp, portfolio_enquiry=pe, request=request)
        return Response({"id": b.id, "badge_type": b.badge_type, "expires_at": b.expires_at}, status=201)

    def delete(self, request, public_id, badge_id):
        b = get_object_or_404(ModelBadge, pk=badge_id, model__public_id__iexact=public_id)
        ts.revoke_badge(b, request.user, request.data.get("reason", "") or request.query_params.get("reason", ""), request)
        return Response(status=204)


class QuoteCreateView(APIView):
    permission_classes = [StaffPerm("quotes_manage")]

    def post(self, request):
        parent = _parent(request.data.get("enquiry", ""))
        lines = []
        for ln in request.data.get("lines", []):
            model = ModelProfile.objects.filter(public_id__iexact=ln.get("model")).first() if ln.get("model") else None
            lines.append({
                "line_type": ln["line_type"], "description": ln["description"][:200], "model": model,
                "quantity": int(ln.get("quantity", 1)), "unit_price_paise": int(ln["unit_price_paise"]),
                "model_payout_paise": int(ln["model_payout_paise"]) if ln.get("model_payout_paise") is not None else None,
            })
        q = cs.create_quote(parent, request.user, lines, tax_paise=int(request.data.get("tax_paise") or 0),
                            valid_until=parse_date(request.data["valid_until"]) if request.data.get("valid_until") else None,
                            message=request.data.get("message", ""), terms=request.data.get("terms", ""), request=request)
        if request.data.get("send"):
            cs.send_quote(q, request.user, request)
            q.refresh_from_db()
        return Response({"id": str(q.id), "reference": q.reference, "status": q.status, "total_paise": q.total_paise}, status=201)


class QuoteSendView(APIView):
    permission_classes = [StaffPerm("quotes_manage")]

    def post(self, request, quote_id):
        q = cs.send_quote(get_object_or_404(Quote, pk=quote_id), request.user, request)
        return Response({"reference": q.reference, "status": q.status})


class BookingCreateView(APIView):
    permission_classes = [StaffPerm("quotes_manage")]

    def post(self, request):
        parent = _parent(request.data.get("enquiry", ""))
        quote = Quote.objects.filter(pk=request.data["accepted_quote"]).first() if request.data.get("accepted_quote") else None
        models = []
        for m in request.data.get("models", []):
            models.append({"model": get_object_or_404(ModelProfile, public_id__iexact=m["public_id"]), "payout_paise": m.get("payout_paise"), "consent": bool(m.get("consent"))})
        b = cs.create_booking(parent, request.user, parse_datetime(request.data["starts_at"]), parse_datetime(request.data["ends_at"]),
                              request.data.get("location_summary", ""), models, accepted_quote=quote, venue=request.data.get("venue", ""), request=request)
        if request.data.get("confirm"):
            cs.confirm_booking(b, request.user, override_reason=request.data.get("override_reason", ""), request=request)
            b.refresh_from_db()
        return Response({"id": str(b.id), "reference": b.reference, "status": b.status}, status=201)


class BookingConfirmView(APIView):
    permission_classes = [StaffPerm("quotes_manage")]

    def post(self, request, booking_id):
        b = cs.confirm_booking(get_object_or_404(Booking, pk=booking_id), request.user, override_reason=request.data.get("override_reason", ""), request=request)
        return Response({"reference": b.reference, "status": b.status})


class PaymentCreateView(APIView):
    permission_classes = [StaffPerm("payments_record")]

    def post(self, request):
        d = request.data
        booking = get_object_or_404(Booking, pk=d["booking"]) if d.get("booking") else None
        pe = get_object_or_404(PortfolioEnquiry, reference=d["portfolio_enquiry"]) if d.get("portfolio_enquiry") else None
        p, created = cs.record_payment(
            request.user, int(d.get("amount_paise") or 0), d.get("kind", "advance"), booking=booking, portfolio_enquiry=pe,
            method=d.get("method", ""), reference=d.get("reference", ""), paid_at=parse_datetime(d["paid_at"]) if d.get("paid_at") else None,
            status=d.get("status", "pending"), idempotency_key=d.get("idempotency_key") or request.headers.get("Idempotency-Key"),
            notes=d.get("notes", ""), payment_link=d.get("payment_link", ""), request=request,
        )
        return Response({"id": str(p.id), "status": p.status, "amount_paise": p.amount_paise, "created": created}, status=201 if created else 200)


class ContractCreateView(APIView):
    permission_classes = [StaffPerm("contracts_manage")]

    def post(self, request):
        d = request.data
        booking = get_object_or_404(Booking, pk=d["booking"])
        model = get_object_or_404(ModelProfile, public_id__iexact=d["model"]) if d.get("model") else None
        c = Contract.objects.create(booking=booking, title=d.get("title", "Contract")[:160], party_type=d.get("party_type", "client"), model=model,
                                    shared_with_party=d.get("shared_with_party") in (True, "true", "1"), scope_summary=d.get("scope_summary", ""))
        audit(request.user, "contract:create", c, request=request)
        if request.FILES.get("file"):
            cs.add_contract_version(c, request.user, request.FILES["file"], is_signed_copy=d.get("is_signed_copy") in (True, "true", "1"), request=request)
        return Response({"id": str(c.id), "status": c.status}, status=201)


class PackageAdminView(APIView):
    permission_classes = [StaffPerm("quotes_manage")]
    FIELDS = ("number", "name", "slug", "price_paise", "edited_photos", "reels", "makeup", "dress_jewellery", "summary", "inclusions", "exclusions", "terms", "featured_eligible", "featured_validity_days", "is_active", "sort_order")

    def post(self, request, pk=None):
        if not request.user.is_superuser and not request.user.has_perm("portfolio.add_portfoliopackage"):
            return Response({"detail": "Missing permission"}, status=403)
        p = PortfolioPackage(**{k: request.data[k] for k in self.FIELDS if k in request.data})
        p.full_clean()
        p.save()
        audit(request.user, "package:create", p, request=request)
        return Response({"id": p.id, "version": p.version}, status=201)

    def patch(self, request, pk=None):
        if not request.user.is_superuser and not request.user.has_perm("portfolio.change_portfoliopackage"):
            return Response({"detail": "Missing permission"}, status=403)
        p = get_object_or_404(PortfolioPackage, pk=pk)
        changes = {}
        for k in self.FIELDS:
            if k in request.data:
                changes[k] = [getattr(p, k), request.data[k]]
                setattr(p, k, request.data[k])
        p.full_clean()
        p.save()
        audit(request.user, "package:update", p, changes={k: [str(a), str(b)] for k, (a, b) in changes.items()}, request=request)
        return Response({"id": p.id, "version": p.version})

