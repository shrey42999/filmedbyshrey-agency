from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from catalog.models import Location
from core.audit import audit
from core.models import SiteSettings
from core.notify import notify
from core.transitions import transition
from talent import media as media_lib
from talent.models import ModelBadge, ModelCategory, ModelLanguage, ModelProfile, ModelWorkLocation, ProfileMedia, ProfileReview

LIVE_LIKE = (ModelProfile.APPROVED, ModelProfile.HIDDEN, ModelProfile.SUSPENDED)


# ---------- profile content -------------------------------------------------

def current_m2m(profile):
    return {
        "languages": [{"id": ml.language_id, "proficiency": ml.proficiency} for ml in profile.languages.all()],
        "category_ids": sorted(profile.categories.values_list("category_id", flat=True)),
        "work_location_ids": sorted(profile.work_locations.values_list("location_id", flat=True)),
    }


def _apply_m2m(profile, data):
    if "languages" in data:
        profile.languages.all().delete()
        ModelLanguage.objects.bulk_create(
            [ModelLanguage(model=profile, language_id=x["id"], proficiency=x.get("proficiency", "")) for x in data["languages"]]
        )
    if "category_ids" in data:
        profile.categories.all().delete()
        ModelCategory.objects.bulk_create([ModelCategory(model=profile, category_id=i) for i in data["category_ids"]])
    if "work_location_ids" in data:
        profile.work_locations.all().delete()
        ModelWorkLocation.objects.bulk_create([ModelWorkLocation(model=profile, location_id=i) for i in data["work_location_ids"]])


def _serialize_scalar(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


@transaction.atomic
def update_profile(profile, scalars, m2m, actor, request=None):
    """Apply a model's edits. On a live profile, material changes go to pending review."""
    material = {}
    immediate = {}
    for k, v in scalars.items():
        if k in ModelProfile.MATERIAL_FIELDS and profile.status in LIVE_LIKE:
            if getattr(profile, k) != v:
                material[k] = _serialize_scalar(v)
        else:
            immediate[k] = v
    for k, v in immediate.items():
        setattr(profile, k, v)

    m2m_material = {}
    if m2m:
        if profile.status in LIVE_LIKE:
            cur = current_m2m(profile)
            for k, v in m2m.items():
                norm = sorted(v, key=lambda x: x["id"]) if k == "languages" else sorted(v)
                curv = sorted(cur[k], key=lambda x: x["id"]) if k == "languages" else cur[k]
                if norm != curv:
                    m2m_material[k] = norm
        else:
            _apply_m2m(profile, m2m)

    if material or m2m_material:
        pending = dict(profile.pending_changes or {})
        pending.update(material)
        pending.update(m2m_material)
        pending["_submitted_at"] = timezone.now().isoformat()
        profile.pending_changes = pending
    profile.save()
    if material or m2m_material:
        audit(actor, "profile:pending_changes", profile, changes={"fields": sorted(list(material) + list(m2m_material))}, request=request)
    return bool(material or m2m_material)


@transaction.atomic
def apply_pending_changes(profile, actor, request=None, message=""):
    pending = dict(profile.pending_changes or {})
    pending.pop("_submitted_at", None)
    if not pending:
        return
    for k in ModelProfile.MATERIAL_FIELDS:
        if k in pending:
            setattr(profile, k, pending[k])
    _apply_m2m(profile, {k: pending[k] for k in ("languages", "category_ids", "work_location_ids") if k in pending})
    profile.pending_changes = {}
    profile.save()
    ProfileReview.objects.create(model=profile, decision="changes_applied", reviewer=actor, snapshot=pending, message_to_model=message)
    audit(actor, "profile:apply_pending", profile, changes={"fields": sorted(pending)}, request=request)
    notify(profile.user, "profile_update", "Your profile updates are live", message or "The agency approved your recent profile changes.", "/model/dashboard")


@transaction.atomic
def discard_pending_changes(profile, actor, message, request=None):
    pending = profile.pending_changes
    profile.pending_changes = {}
    profile.save(update_fields=["pending_changes", "updated_at"])
    ProfileReview.objects.create(model=profile, decision="changes_discarded", reviewer=actor, snapshot=pending, message_to_model=message)
    audit(actor, "profile:discard_pending", profile, reason=message, request=request)
    notify(profile.user, "profile_update", "Your profile updates were not published", message, "/model/profile")


# ---------- submission & review --------------------------------------------

def detail_problems(profile, site=None):
    site = site or SiteSettings.get()
    problems = []
    required = {
        "display_name": "Display name", "gender": "Gender", "date_of_birth": "Date of birth",
        "legal_name": "Full legal name", "height_cm": "Height in cm",
        "current_state_id": "Current state", "current_city_id": "Current city", "current_area": "Current area",
        "instagram_handle": "Instagram username",
        "home_state_id": "Home state", "home_city_id": "Home city", "experience_level": "Experience",
    }
    for f, label in required.items():
        value = getattr(profile, f)
        if not value or (isinstance(value, str) and not value.strip()):
            problems.append(f"{label} is required.")
    if profile.followers_reported is None:
        problems.append("Instagram follower count is required.")
    if profile.date_of_birth and profile.age is not None and profile.age < site.min_model_age:
        problems.append(f"Models must be at least {site.min_model_age} years old.")
    if not profile.languages.exists():
        problems.append("Add at least one language.")
    if not profile.categories.exists():
        problems.append("Choose at least one work category.")
    if not profile.session_rate_paise:
        problems.append("Enter your expected session rate (kept private).")
    return problems


def submission_problems(profile, site=None, *, details=None):
    site = site or SiteSettings.get()
    problems = detail_problems(profile, site) if details is None else list(details)
    if not profile.publish_consent_at:
        problems.append("Please give consent to display your approved profile details, photos and intro video.")
    usable = profile.media.exclude(moderation_state=ProfileMedia.REJECTED).count()
    if usable < site.min_photos_to_publish:
        problems.append("Upload at least one photo.")
    if not profile.user.email_verified and settings.REQUIRE_EMAIL_VERIFICATION:
        problems.append("Verify your email address first.")
    return problems


@transaction.atomic
def submit_for_review(profile, actor, request=None, *, immediate_review=False, publish_consent=None):
    profile = ModelProfile.objects.select_for_update().get(pk=profile.pk)
    if publish_consent is True and not profile.publish_consent_at:
        profile.publish_consent_at = timezone.now()
    problems = submission_problems(profile)
    if problems:
        raise ValidationError(problems)
    transition(profile, ModelProfile.SUBMITTED, actor, request=request, save=False)
    profile.submitted_at = timezone.now()
    profile.review_message = ""
    profile.save()
    if immediate_review:
        return profile
    from core.notify import notify_agency

    notify_agency("Model profile submitted for review", f"{profile.public_id} submitted their profile.", f"/staff/talent/modelprofile/{profile.pk}/change/")
    return profile


def require_photo(profile):
    if not profile.media.filter(moderation_state=ProfileMedia.APPROVED).exists():
        raise ValidationError("Add at least one photo to publish the profile.")


def _publish_media(profile):
    for m in profile.media.filter(moderation_state=ProfileMedia.APPROVED):
        if not m.public_image:
            media_lib.publish(m)
            m.save(update_fields=["public_image", "public_thumb"])


def _unpublish_media(profile):
    for m in profile.media.exclude(public_image=""):
        media_lib.unpublish(m)
        m.save(update_fields=["public_image", "public_thumb"])


def save_photo(media):
    # Eligibility is automatic. Only live profiles get public derivatives.
    media.moderation_state = ProfileMedia.APPROVED
    if media.model.status == ModelProfile.APPROVED:
        media_lib.publish(media)
    media.save()
    _ensure_cover(media.model)


def _ensure_cover(profile):
    approved = profile.media.filter(moderation_state=ProfileMedia.APPROVED)
    if approved.exists() and not approved.filter(is_cover=True).exists():
        first = approved.order_by("order", "created_at").first()
        profile.media.update(is_cover=False)
        ProfileMedia.objects.filter(pk=first.pk).update(is_cover=True)


@transaction.atomic
def review_profile(profile, decision, actor, message="", internal_notes="", request=None):
    site = SiteSettings.get()
    if decision == "approved":
        problems = submission_problems(profile, site)
        if problems:
            raise ValidationError(problems)
        require_photo(profile)
        if profile.age is not None and profile.age < site.min_model_age:
            raise ValidationError(f"Model is under the minimum age of {site.min_model_age}.")
        if profile.status == ModelProfile.SUBMITTED:
            transition(profile, ModelProfile.UNDER_REVIEW, actor, request=request)
        transition(profile, ModelProfile.APPROVED, actor, reason=internal_notes, request=request, save=False)
        profile.approved_at = profile.approved_at or timezone.now()
        profile.review_message = message
        if profile.followers_reported is not None and profile.instagram_followers is None:
            profile.instagram_followers = profile.followers_reported
            profile.followers_status = "self_reported"
            profile.followers_checked_at = timezone.now()
        profile.save()
        _ensure_cover(profile)
        _publish_media(profile)
        notify(profile.user, "profile_approved", "Your profile is approved and live", message or "Brands can now discover your profile through the agency.", "/model/dashboard")
    elif decision in ("changes_requested", "rejected"):
        if not message:
            raise ValidationError("Please include a message to the model explaining what to change.")
        if profile.status == ModelProfile.SUBMITTED and decision == "rejected":
            transition(profile, ModelProfile.UNDER_REVIEW, actor, request=request)
        transition(profile, decision, actor, reason=internal_notes, request=request, save=False)
        profile.review_message = message
        profile.save()
        _unpublish_media(profile)
        title = "Changes requested on your profile" if decision == "changes_requested" else "Your profile was not approved"
        notify(profile.user, f"profile_{decision}", title, message, "/model/profile")
    else:
        raise ValidationError("Unknown decision")
    ProfileReview.objects.create(model=profile, decision=decision, message_to_model=message, internal_notes=internal_notes, reviewer=actor)
    return profile


@transaction.atomic
def set_visibility(profile, new_status, actor, reason="", request=None):
    """Staff/model hide, suspend, archive or restore a profile."""
    transition(profile, new_status, actor, reason=reason, request=request)
    if new_status == ModelProfile.APPROVED:
        require_photo(profile)
        _ensure_cover(profile)
        _publish_media(profile)
    else:
        _unpublish_media(profile)
    return profile


@transaction.atomic
def approve_followers(profile, count, status, actor, request=None):
    old = profile.instagram_followers
    profile.instagram_followers = count
    profile.followers_status = status
    profile.followers_checked_at = timezone.now()
    profile.save(update_fields=["instagram_followers", "followers_status", "followers_checked_at", "updated_at"])
    audit(actor, "followers:approve", profile, changes={"instagram_followers": [old, count], "status": status}, request=request)


# ---------- badges ----------------------------------------------------------

@transaction.atomic
def grant_badge(profile, badge_type, source, reason, actor, expires_at=None, portfolio_enquiry=None, request=None):
    if not reason:
        raise ValidationError("A reason is required for every badge assignment.")
    if badge_type == ModelBadge.FEATURED:
        if source == "identity_check":
            raise ValidationError("Featured status comes from a portfolio shoot, not identity verification.")
        if source == "portfolio_shoot":
            pe = portfolio_enquiry
            if pe is None or pe.model_id != profile.pk:
                raise ValidationError("Link the model's delivered portfolio shoot.")
            if pe.status not in ("delivered", "closed"):
                raise ValidationError("The portfolio shoot must be delivered before Featured can be activated.")
            if not pe.package_snapshot.get("featured_eligible"):
                raise ValidationError("That package is not configured as eligible for Featured.")
            if not pe.eligible_for_featured:
                raise ValidationError("Confirm on the portfolio enquiry that the delivered shoot meets the featured policy.")
            if expires_at is None:
                days = pe.package.featured_validity_days or SiteSettings.get().featured_default_validity_days
                if days:
                    expires_at = timezone.now() + timedelta(days=days)
    if badge_type == ModelBadge.VERIFIED and source not in ("identity_check", "other"):
        raise ValidationError("Verified means identity/profile was checked; a paid shoot alone doesn't verify identity.")
    # Close any currently-active badge of the same type (keeps history).
    ModelBadge.objects.filter(model=profile, badge_type=badge_type, is_active=True).update(
        is_active=False, revoked_at=timezone.now(), revoked_by=actor
    )
    badge = ModelBadge.objects.create(
        model=profile, badge_type=badge_type, source=source, reason=reason, assigned_by=actor,
        expires_at=expires_at, portfolio_enquiry=portfolio_enquiry,
    )
    audit(actor, f"badge:grant:{badge_type}", profile, changes={"source": source, "expires_at": expires_at.isoformat() if expires_at else None}, reason=reason, request=request)
    label = "Featured" if badge_type == ModelBadge.FEATURED else "Verified"
    notify(profile.user, "badge", f"You're now {label}", f"The agency added a {label} badge to your profile.", "/model/dashboard")
    return badge


@transaction.atomic
def revoke_badge(badge, actor, reason, request=None):
    if not reason:
        raise ValidationError("A reason is required to revoke a badge.")
    badge.is_active = False
    badge.revoked_at = timezone.now()
    badge.revoked_by = actor
    badge.save(update_fields=["is_active", "revoked_at", "revoked_by", "updated_at"])
    audit(actor, f"badge:revoke:{badge.badge_type}", badge.model, reason=reason, request=request)


def validate_location_ids(ids, kinds=None):
    locs = list(Location.objects.filter(pk__in=ids, is_active=True))
    if len(locs) != len(set(ids)):
        raise ValidationError("Unknown location selected.")
    if kinds and any(loc.kind not in kinds for loc in locs):
        raise ValidationError("Invalid location type.")
    return locs


def validate_dictionary_ids(model_cls, ids):
    found = model_cls.objects.filter(pk__in=ids, is_active=True).count()
    if found != len(set(ids)):
        raise ValidationError("Unknown option selected.")

