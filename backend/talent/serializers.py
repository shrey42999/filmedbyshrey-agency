"""Serializers.

PRIVACY RULE: client/guest serializers are explicit allow-lists. They never include contact
details, DOB, legal name, Instagram handle/URL, private rates (unless policy allows a
display price), staff notes, payouts or private file keys.
"""
import re
from datetime import date

from rest_framework import serializers

from catalog.models import Language, Location, WorkCategory
from core.models import SiteSettings
from core.moderation import validate_no_contact
from talent.video import READY, payload as intro_payload
from talent.filters import follower_band, format_count
from talent.models import ModelLanguage, ModelProfile, ProfileMedia


def _loc_name(loc):
    return loc.name if loc else None


def pricing_for(profile, site):
    if site.price_visibility == SiteSettings.PRICE_RATE and profile.session_rate_paise:
        return {"mode": "rate", "amount_paise": profile.session_rate_paise, "unit": "session", "hours": profile.session_hours}
    if site.price_visibility == SiteSettings.PRICE_AGENCY and profile.session_rate_paise:
        amt = profile.session_rate_paise * (100 + site.agency_markup_percent) // 100
        return {"mode": "rate", "amount_paise": amt, "unit": "session", "hours": profile.session_hours}
    return {"mode": "request_quote"}


def _media_public(m):
    return {"id": str(m.id), "url": m.public_image.url, "thumb_url": m.public_thumb.url, "width": m.width, "height": m.height}


def _approved_media(profile):
    items = getattr(profile, "_prefetched_objects_cache", {}).get("media")
    items = items if items is not None else profile.media.all()
    return [m for m in items if m.moderation_state == ProfileMedia.APPROVED and m.public_image]


def _cover(profile):
    media = _approved_media(profile)
    cover = next((m for m in media if m.is_cover), media[0] if media else None)
    return cover


def talent_card(profile, site, preview=False):
    """Directory card DTO. `preview` is the reduced guest view."""
    cover = _cover(profile)
    data = {
        "public_id": profile.public_id,
        "display_name": profile.public_name(site),
        "base_city": _loc_name(profile.current_city or profile.home_city),
        "base_state": _loc_name(profile.current_state or profile.home_state),
        "categories": [mc.category.name for mc in profile.categories.all()],
        "verified": bool(getattr(profile, "is_verified", False)),
        "featured": bool(getattr(profile, "is_featured", False)),
        "cover_url": cover.public_image.url if cover else None,
        "cover_thumb_url": cover.public_thumb.url if cover else None,
    }
    if preview:
        data["preview"] = True
        return data
    data.update(
        {
            "age": profile.age,
            "gender": profile.get_gender_display() if profile.gender not in ("", "prefer_not") else None,
            "languages": [ml.language.name for ml in profile.languages.all()],
            "instagram_followers": profile.instagram_followers,
            "followers_display": format_count(profile.instagram_followers),
            "followers_band": follower_band(profile.instagram_followers),
            "followers_status": profile.followers_status if profile.instagram_followers is not None else None,
            "experience": profile.get_experience_level_display() if profile.experience_level else None,
            "pricing": pricing_for(profile, site),
            "preview": False,
        }
    )
    return data


def talent_detail(profile, site, preview=False):
    data = talent_card(profile, site, preview=preview)
    if preview:
        return data
    work = []
    for wl in profile.work_locations.all():
        work.append(str(wl.location))
    data.update(
        {
            "base_area": profile.current_area or None,
            "work_locations": work,
            "travel_preference": profile.get_travel_preference_display(),
            "languages_detail": [{"name": ml.language.name, "proficiency": ml.get_proficiency_display() if ml.proficiency else None} for ml in profile.languages.all()],
            "experience_years": profile.experience_years,
            "experience_notes": profile.experience_notes,
            "height_cm": profile.height_cm,
            "measurements": profile.measurements if profile.show_measurements else None,
            "appearance": profile.get_appearance_display() if (profile.show_appearance and profile.appearance and profile.appearance != "prefer_not") else None,
            "bio": profile.bio,
            "skills": profile.skills,
            "availability_notes": profile.availability_notes,
            "available_from": profile.available_from.isoformat() if profile.available_from else None,
            "followers_checked_at": profile.followers_checked_at.date().isoformat() if profile.followers_checked_at else None,
            "intro_url": f"/api/v1/intro/{profile.intro_video.pk}" if getattr(profile, "intro_video", None) and profile.intro_video.state in READY else None,
            "gallery": [_media_public(m) for m in _approved_media(profile)],
        }
    )
    return data


# ---------- model's own profile (owner view) --------------------------------

class LanguageEntry(serializers.Serializer):
    id = serializers.IntegerField()
    proficiency = serializers.ChoiceField(choices=[c[0] for c in ModelLanguage.PROFICIENCY], required=False, allow_blank=True, default="")


class MyProfileSerializer(serializers.ModelSerializer):
    """Owner-only. Staff-managed fields are read-only (status, badges, approved followers)."""

    languages = LanguageEntry(many=True, required=False, write_only=True)
    category_ids = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    work_location_ids = serializers.ListField(child=serializers.IntegerField(), required=False, write_only=True)
    publish_consent = serializers.BooleanField(required=False, write_only=True)
    session_rate = serializers.IntegerField(required=False, allow_null=True, min_value=0, max_value=100_000_000, write_only=True, help_text="Rupees")

    class Meta:
        model = ModelProfile
        fields = [
            "display_name", "gender", "gender_description", "home_state", "home_city", "home_area", "current_state", "current_city", "current_area", "travel_preference",
            "experience_level", "experience_years", "experience_notes", "height_cm", "measurements", "show_measurements",
            "appearance", "show_appearance", "bio", "skills", "availability_notes", "available_from",
            "legal_name", "date_of_birth", "session_hours", "additional_rates",
            "languages", "category_ids", "work_location_ids", "publish_consent", "session_rate",
        ]
        extra_kwargs = {"home_state": {"required": False}, "home_city": {"required": False}, "home_area": {"required": False}}

    def validate_current_area(self, v):
        return validate_no_contact(v, "Current area")

    def validate_bio(self, v):
        return validate_no_contact(v, "Bio")

    def validate_skills(self, v):
        return validate_no_contact(v, "Skills")

    def validate_experience_notes(self, v):
        return validate_no_contact(v, "Experience notes")

    def validate_display_name(self, v):
        return validate_no_contact(v, "Display name")

    def validate_availability_notes(self, v):
        return validate_no_contact(v, "Availability notes")

    def validate_date_of_birth(self, v):
        if v and (v > date.today() or v.year < 1920):
            raise serializers.ValidationError("Enter a valid date of birth.")
        return v

    def validate_additional_rates(self, v):
        if not isinstance(v, list) or len(v) > 6:
            raise serializers.ValidationError("Invalid rates.")
        out = []
        for r in v:
            unit = str(r.get("unit", ""))[:30]
            amt = r.get("amount")
            if not unit or not isinstance(amt, int) or amt < 0:
                raise serializers.ValidationError("Each rate needs a unit and a non-negative rupee amount.")
            out.append({"unit": unit, "amount_paise": amt * 100})
        return out

    def validate(self, attrs):
        if self.instance and self.instance.status in (ModelProfile.SUBMITTED, ModelProfile.UNDER_REVIEW,
                                                      ModelProfile.APPROVED, ModelProfile.HIDDEN):
            missing = {key: "This field is required." for key in (
                "legal_name", "height_cm", "current_state", "current_city", "current_area", "home_state", "home_city"
            ) if key in attrs and not attrs[key] and getattr(self.instance, key)}
            if missing:
                raise serializers.ValidationError(missing)
        state = attrs.get("current_state", getattr(self.instance, "current_state", None))
        current = attrs.get("current_city", getattr(self.instance, "current_city", None))
        if attrs.get("current_area") and not current:
            raise serializers.ValidationError({"current_area": "Choose your current city first."})
        if self.instance and current != self.instance.current_city and "current_area" not in attrs:
            if self.instance.current_area and self.instance.status in (ModelProfile.SUBMITTED, ModelProfile.UNDER_REVIEW,
                                                                     ModelProfile.APPROVED, ModelProfile.HIDDEN):
                raise serializers.ValidationError({"current_area": "Enter the area for your new city."})
            attrs["current_area"] = ""
        if state and state.kind != Location.STATE:
            raise serializers.ValidationError({"current_state": "Choose a state."})
        if bool(state) != bool(current) or (current and (current.kind != Location.CITY or current.parent_id != state.pk)):
            raise serializers.ValidationError({"current_city": "Choose a current city in the selected state, or clear both fields."})
        st, city, area = (attrs.get(k, getattr(self.instance, k, None)) for k in ("home_state", "home_city", "home_area"))
        if st and st.kind != Location.STATE:
            raise serializers.ValidationError({"home_state": "Choose a state."})
        if city and (city.kind != Location.CITY or not st or city.parent_id != st.pk):
            raise serializers.ValidationError({"home_city": "Choose a city in the selected state."})
        if area and (area.kind != Location.AREA or (city and area.parent_id != city.pk)):
            raise serializers.ValidationError({"home_area": "Choose an area in the selected city."})
        if "languages" in attrs:
            ids = [x["id"] for x in attrs["languages"]]
            if len(ids) != len(set(ids)) or Language.objects.filter(pk__in=ids, is_active=True).count() != len(ids):
                raise serializers.ValidationError({"languages": "Unknown language."})
        if "category_ids" in attrs:
            ids = attrs["category_ids"]
            if WorkCategory.objects.filter(pk__in=ids, is_active=True).count() != len(set(ids)):
                raise serializers.ValidationError({"category_ids": "Unknown category."})
        if "work_location_ids" in attrs:
            ids = attrs["work_location_ids"]
            if len(ids) > 30 or Location.objects.filter(pk__in=ids, is_active=True).count() != len(set(ids)):
                raise serializers.ValidationError({"work_location_ids": "Unknown location."})
        return attrs


def my_profile_payload(profile, site):
    from talent.services import current_m2m, detail_problems, submission_problems

    onboarding = profile.status in ("draft", "changes_requested", "rejected")
    details = detail_problems(profile, site) if onboarding else []

    m2m = current_m2m(profile)
    media = list(profile.media.all())
    badges = [b for b in profile.badges.all() if b.currently_active]
    return {
        "public_id": profile.public_id,
        "status": profile.status,
        "status_label": profile.get_status_display(),
        "review_message": profile.review_message,
        "pending_changes": sorted(k for k in (profile.pending_changes or {}) if not k.startswith("_")),
        "is_live": profile.status == ModelProfile.APPROVED,
        "display_name": profile.display_name,
        "gender": profile.gender,
        "gender_description": profile.gender_description,
        "current_state": profile.current_state_id,
        "current_city": profile.current_city_id,
        "current_area": profile.current_area,
        "home_state": profile.home_state_id,
        "home_city": profile.home_city_id,
        "home_area": profile.home_area_id,
        "travel_preference": profile.travel_preference,
        "experience_level": profile.experience_level,
        "experience_years": profile.experience_years,
        "experience_notes": profile.experience_notes,
        "height_cm": profile.height_cm,
        "measurements": profile.measurements,
        "show_measurements": profile.show_measurements,
        "appearance": profile.appearance,
        "show_appearance": profile.show_appearance,
        "bio": profile.bio,
        "skills": profile.skills,
        "availability_notes": profile.availability_notes,
        "available_from": profile.available_from,
        "legal_name": profile.legal_name,
        "date_of_birth": profile.date_of_birth,
        "age": profile.age,
        "session_rate": profile.session_rate_paise // 100 if profile.session_rate_paise is not None else None,
        "session_hours": profile.session_hours,
        "additional_rates": [{"unit": r["unit"], "amount": r["amount_paise"] // 100} for r in profile.additional_rates or []],
        "languages": m2m["languages"],
        "category_ids": m2m["category_ids"],
        "work_location_ids": m2m["work_location_ids"],
        "work_locations": [{"id": wl.location_id, "label": str(wl.location)} for wl in profile.work_locations.select_related("location__parent")],
        "publish_consent": bool(profile.publish_consent_at),
        "instagram": {
            "handle": profile.instagram_handle,
            "url": profile.instagram_url,
            "followers_reported": profile.followers_reported,
            "followers_approved": profile.instagram_followers,
            "followers_status": profile.followers_status,
            "followers_checked_at": profile.followers_checked_at,
            "update_pending": profile.followers_reported is not None and profile.followers_reported != profile.instagram_followers and profile.status in ("approved", "hidden"),
        },
        "intro": intro_payload(getattr(profile, "intro_video", None)),
        "media": [my_media_payload(m) for m in media],
        "badges": [{"type": b.badge_type, "expires_at": b.expires_at, "started_at": b.started_at} for b in badges],
        "detail_problems": details,
        "submission_problems": submission_problems(profile, site, details=details) if onboarding else [],
        "min_photos": site.min_photos_to_publish,
        "max_photos": site.max_photos,
        "max_photo_mb": site.max_photo_mb,
    }


def my_media_payload(m):
    return {
        "id": str(m.id),
        "preview_url": f"/api/v1/model/me/media/{m.id}/preview",
        "thumb_url": f"/api/v1/model/me/media/{m.id}/preview?size=thumb",
        "moderation_state": m.moderation_state,
        "rejection_reason": m.rejection_reason,
        "is_cover": m.is_cover,
        "order": m.order,
        "kind": m.kind,
        "width": m.width,
        "height": m.height,
    }


class SocialSerializer(serializers.Serializer):
    handle = serializers.CharField(max_length=60, required=False, allow_blank=True)
    url = serializers.URLField(required=False, allow_blank=True)
    followers = serializers.IntegerField(min_value=0, max_value=2_000_000_000, required=False, allow_null=True)

    def validate_handle(self, v):
        v = v.strip().lstrip("@")
        if v and not re.fullmatch(r"[A-Za-z0-9._]{1,30}", v):
            raise serializers.ValidationError("Enter a valid Instagram username.")
        return v

    def validate_url(self, v):
        if v and "instagram.com/" not in v.lower():
            raise serializers.ValidationError("Enter an instagram.com profile link.")
        return v
