from rest_framework import serializers
from django.db import transaction
from django.db.models import Max, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import audit
from core.files import serve_private
from core.models import SiteSettings
from core.permissions import IsClient, IsModel, staff_allowed
from talent import media as media_lib
from talent import services
from talent.filters import apply_filters
from talent.models import ModelCategory, ModelLanguage, ModelProfile, ModelWorkLocation, ProfileMedia
from talent.serializers import MyProfileSerializer, SocialSerializer, my_media_payload, my_profile_payload, talent_card, talent_detail

PAGE_SIZE = 24


def public_queryset():
    return (
        ModelProfile.objects.publicly_visible()
        .with_badges()
        .select_related("current_city", "current_state", "home_city", "home_state", "home_area", "user")
        .prefetch_related(
            Prefetch("categories", queryset=ModelCategory.objects.select_related("category")),
            Prefetch("languages", queryset=ModelLanguage.objects.select_related("language")),
            Prefetch("media", queryset=ProfileMedia.objects.filter(moderation_state=ProfileMedia.APPROVED).exclude(public_image="")),
        )
    )


class TalentListView(APIView):
    permission_classes = [IsClient]

    def get(self, request):
        site = SiteSettings.get()
        allow_budget = site.price_visibility != SiteSettings.PRICE_QUOTE
        params = request.query_params
        qs = apply_filters(public_queryset(), params, site=site, allow_budget=allow_budget)
        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except ValueError:
            page = 1
        total = qs.count()
        items = list(qs[(page - 1) * PAGE_SIZE : page * PAGE_SIZE])
        return Response(
            {
                "count": total,
                "page": page,
                "page_size": PAGE_SIZE,
                "pages": (total + PAGE_SIZE - 1) // PAGE_SIZE,
                "preview": False,
                "pricing_filter": allow_budget,
                "appearance_filter": site.appearance_filter_enabled,
                "results": [talent_card(p, site, preview=False) for p in items],
            }
        )


class TalentDetailView(APIView):
    permission_classes = [IsClient]

    def get(self, request, public_id):
        site = SiteSettings.get()
        profile = public_queryset().prefetch_related("work_locations__location__parent").filter(public_id__iexact=public_id).first()
        if profile is None:
            raise Http404
        data = talent_detail(profile, site, preview=False)
        data["shortlisted"] = request.user.shortlist.filter(model=profile).exists()
        return Response(data)


class FeaturedView(APIView):
    permission_classes = [IsClient]

    """Home page featured section: only eligible, approved profiles with an active featured badge."""

    def get(self, request):
        site = SiteSettings.get()
        qs = public_queryset().filter(is_featured=True).order_by("-approved_at")[:8]
        return Response({"results": [talent_card(p, site, preview=True) for p in qs]})


# ---------- model portal -----------------------------------------------------

def _my_profile(request):
    profile, _ = ModelProfile.objects.get_or_create(user=request.user)
    return profile


class MyProfileView(APIView):
    permission_classes = [IsModel]

    def get(self, request):
        p = _my_profile(request)
        return Response(my_profile_payload(p, SiteSettings.get()))

    @transaction.atomic
    def patch(self, request):
        p = _my_profile(request)
        if p.status in (ModelProfile.SUSPENDED, ModelProfile.ARCHIVED):
            return Response({"detail": "This profile can't be edited right now. Please contact the agency."}, status=403)
        s = MyProfileSerializer(p, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        d = dict(s.validated_data)
        m2m = {k: d.pop(k) for k in ("languages", "category_ids", "work_location_ids") if k in d}
        if "languages" in m2m:
            m2m["languages"] = [{"id": x["id"], "proficiency": x.get("proficiency", "")} for x in m2m["languages"]]
        consent = d.pop("publish_consent", None)
        rate = d.pop("session_rate", "__missing__")
        if consent is True and not p.publish_consent_at:
            d["publish_consent_at"] = timezone.now()
        elif consent is False:
            d["publish_consent_at"] = None
        if rate != "__missing__":
            d["session_rate_paise"] = rate * 100 if rate is not None else None
        # Model may not change DOB after approval without staff (age is client-facing).
        if p.status in services.LIVE_LIKE and "date_of_birth" in d and d["date_of_birth"] != p.date_of_birth:
            return Response({"date_of_birth": ["Contact the agency to correct your date of birth."]}, status=400)
        for field in ("current_state", "current_city", "home_state", "home_city", "home_area"):
            if field in d:
                location = d.pop(field)
                d[field + "_id"] = location.pk if location else None
        if "instagram" in request.data:
            save_social(p, request.data["instagram"])
        pending = services.update_profile(p, d, m2m, request.user, request)
        p.refresh_from_db()
        if consent is False and p.status == ModelProfile.APPROVED:
            services.set_visibility(p, ModelProfile.HIDDEN, request.user, reason="Consent withdrawn", request=request)
        payload = my_profile_payload(p, SiteSettings.get())
        payload["saved_pending_review"] = pending
        return Response(payload)


class SubmitView(APIView):
    permission_classes = [IsModel]

    def post(self, request):
        p = _my_profile(request)
        if p.status not in (ModelProfile.DRAFT, ModelProfile.CHANGES_REQUESTED, ModelProfile.REJECTED, ModelProfile.HIDDEN):
            return Response({"detail": "Your profile is already submitted or live."}, status=400)
        if "publish_consent" in request.data and request.data["publish_consent"] is not True:
            return Response({"detail": "Confirm publishing consent before submitting."}, status=400)
        p = services.submit_for_review(p, request.user, request, publish_consent=request.data.get("publish_consent"))
        return Response(my_profile_payload(p, SiteSettings.get()))


class VisibilityView(APIView):
    """Model can unpublish (hide) their live profile, or restore it if nothing changed."""

    permission_classes = [IsModel]

    def post(self, request):
        p = _my_profile(request)
        action = request.data.get("action")
        if action == "hide" and p.status == ModelProfile.APPROVED:
            services.set_visibility(p, ModelProfile.HIDDEN, request.user, reason="Unpublished by model", request=request)
        elif action == "show" and p.status == ModelProfile.HIDDEN:
            if not p.publish_consent_at:
                return Response({"detail": "Give publishing consent first."}, status=400)
            from django.contrib.contenttypes.models import ContentType

            from core.models import AuditLog

            last = AuditLog.objects.filter(content_type=ContentType.objects.get_for_model(ModelProfile), object_id=str(p.pk), action="status:hidden").first()
            if last and last.actor_id != request.user.pk:
                return Response({"detail": "The agency hid this profile. Please contact them to restore it."}, status=403)
            if request.user.deletion_requested_at:
                return Response({"detail": "Your account has a pending deletion request."}, status=400)
            services.set_visibility(p, ModelProfile.APPROVED, request.user, reason="Republished by model", request=request)
        else:
            return Response({"detail": "That change isn't available."}, status=400)
        return Response(my_profile_payload(p, SiteSettings.get()))


def save_social(p, data):
    s = SocialSerializer(data=data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    if p.status in (*services.LIVE_LIKE, ModelProfile.SUBMITTED, ModelProfile.UNDER_REVIEW):
        if p.instagram_handle and "handle" in d and not d["handle"]:
            raise serializers.ValidationError({"handle": "Instagram username is required."})
        if p.followers_reported is not None and "followers" in d and d["followers"] is None:
            raise serializers.ValidationError({"followers": "Instagram follower count is required."})
    fields = []
    if "handle" in d:
        p.instagram_handle = d["handle"]
        fields.append("instagram_handle")
    if "url" in d:
        p.instagram_url = d["url"]
        fields.append("instagram_url")
    if "followers" in d and d["followers"] != p.followers_reported:
        p.followers_reported = d["followers"]
        fields.append("followers_reported")
        if p.status not in services.LIVE_LIKE:
            # Not public yet: approval will review the count.
            p.followers_status = "unverified"
            fields.append("followers_status")
    p.save(update_fields=fields + ["updated_at"])
    if "followers_reported" in fields and p.status in services.LIVE_LIKE and d["followers"] != p.instagram_followers:
        from core.notify import notify_agency

        notify_agency("Follower count update to review", f"{p.public_id} updated their follower count.", f"/staff/talent/modelprofile/{p.pk}/change/")


class SocialView(APIView):
    permission_classes = [IsModel]

    def post(self, request):
        return self.patch(request)

    def patch(self, request):
        p = _my_profile(request)
        save_social(p, request.data)
        return Response(my_profile_payload(p, SiteSettings.get())["instagram"])


class MyMediaView(APIView):
    permission_classes = [IsModel]

    def get(self, request):
        p = _my_profile(request)
        return Response([my_media_payload(m) for m in p.media.all()])

    @transaction.atomic
    def post(self, request):
        p = ModelProfile.objects.select_for_update().get(pk=_my_profile(request).pk)
        site = SiteSettings.get()
        if p.status in (ModelProfile.SUSPENDED, ModelProfile.ARCHIVED):
            return Response({"detail": "Uploads are disabled for this profile."}, status=403)
        files = request.FILES.getlist("file") or request.FILES.getlist("files")
        if not files:
            return Response({"detail": "Choose a photo to upload."}, status=400)
        if request.data.get("consent") not in ("true", "1", True, "on"):
            return Response({"detail": "Confirm you own these photos and consent to them being shown to clients."}, status=400)
        existing = p.media.exclude(moderation_state=ProfileMedia.REJECTED).count()
        if existing + len(files) > site.max_photos:
            return Response({"detail": f"You can have up to {site.max_photos} photos."}, status=400)
        created, errors = [], []
        next_order = (p.media.aggregate(m=Max("order"))["m"] or 0) + 1
        for f in files:
            try:
                img, _fmt = media_lib.inspect_upload(f, site.max_photo_mb)
            except media_lib.MediaError as e:
                errors.append({"file": f.name[:80], "error": str(e)})
                continue
            m = ProfileMedia(model=p, order=next_order, kind=request.data.get("kind") if request.data.get("kind") in dict(ProfileMedia.KINDS) and request.data.get("kind") != "portfolio_shoot" else "look", consent_confirmed=True)
            m.original.save(f"x.{_fmt.lower()}", f, save=False)
            media_lib.make_derivatives(m, img)
            services.save_photo(m)
            next_order += 1
            created.append(m)
        if created:
            audit(request.user, "media:upload", p, changes={"count": len(created)}, request=request)
        return Response({"created": [my_media_payload(m) for m in created], "errors": errors}, status=201 if created else 400)


class MyMediaItemView(APIView):
    permission_classes = [IsModel]

    def _get(self, request, media_id):
        return get_object_or_404(ProfileMedia, pk=media_id, model__user=request.user)

    def patch(self, request, media_id):
        m = self._get(request, media_id)
        if "is_cover" in request.data and request.data["is_cover"] in (True, "true", 1):
            if m.moderation_state == ProfileMedia.REJECTED:
                return Response({"detail": "A rejected photo can't be the cover."}, status=400)
            ProfileMedia.objects.filter(model=m.model).update(is_cover=False)
            m.is_cover = True
            m.save(update_fields=["is_cover"])
        if "kind" in request.data and request.data["kind"] in dict(ProfileMedia.KINDS) and request.data["kind"] != "portfolio_shoot":
            m.kind = request.data["kind"]
            m.save(update_fields=["kind"])
        return Response(my_media_payload(m))

    @transaction.atomic
    def delete(self, request, media_id):
        profile = ModelProfile.objects.select_for_update().get(pk=_my_profile(request).pk)
        m = get_object_or_404(profile.media, pk=media_id)
        if (profile.status in (ModelProfile.SUBMITTED, ModelProfile.UNDER_REVIEW, ModelProfile.APPROVED, ModelProfile.HIDDEN)
                and m.moderation_state != ProfileMedia.REJECTED
                and not profile.media.exclude(pk=m.pk).exclude(moderation_state=ProfileMedia.REJECTED).exists()):
            return Response({"detail": "Upload another photo before deleting the last one."}, status=400)
        was_cover = m.is_cover
        media_lib.delete_all_files(m)
        m.delete()
        if was_cover:
            services._ensure_cover(profile)
        audit(request.user, "media:delete", profile, request=request)
        return Response(status=204)


class MyMediaReorderView(APIView):
    permission_classes = [IsModel]

    def post(self, request):
        p = _my_profile(request)
        ids = request.data.get("ids") or []
        mine = {str(x) for x in p.media.values_list("id", flat=True)}
        if not isinstance(ids, list) or set(map(str, ids)) != mine:
            return Response({"detail": "Send every photo id exactly once."}, status=400)
        for i, mid in enumerate(ids):
            ProfileMedia.objects.filter(pk=mid, model=p).update(order=i)
        return Response([my_media_payload(m) for m in p.media.all()])


class MyMediaPreviewView(APIView):
    """Owner (or authorized staff) preview of private derivatives, including unapproved photos."""

    def get(self, request, media_id):
        u = request.user
        if not u.is_authenticated:
            raise Http404
        m = get_object_or_404(ProfileMedia, pk=media_id)
        if not (m.model.user_id == u.pk or staff_allowed(u, "models_review")):
            raise Http404
        field = m.private_thumb if request.query_params.get("size") == "thumb" else m.private_derivative
        if request.query_params.get("size") == "original":
            if not staff_allowed(u, "models_private_read") and m.model.user_id != u.pk:
                raise Http404
            field = m.original
        return serve_private(field.storage, field.name)
