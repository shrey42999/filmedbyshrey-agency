from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from core.audit import audit
from core.notify import notify
from talent.models import ModelBadge


@shared_task
def expire_badges():
    now = timezone.now()
    expired = ModelBadge.objects.filter(is_active=True, expires_at__isnull=False, expires_at__lte=now).select_related("model__user")
    n = 0
    for b in expired:
        b.is_active = False
        b.save(update_fields=["is_active", "updated_at"])
        audit(None, f"badge:expired:{b.badge_type}", b.model)
        notify(b.model.user, "badge_expired", f"Your {b.get_badge_type_display().split(' (')[0]} badge has expired", "Contact the agency to renew it.", "/model/dashboard")
        n += 1
    return n


@shared_task
def badge_expiry_reminders(days=14):
    soon = timezone.now() + timedelta(days=days)
    qs = ModelBadge.objects.filter(is_active=True, expiry_reminder_sent=False, expires_at__isnull=False, expires_at__lte=soon, expires_at__gt=timezone.now())
    for b in qs.select_related("model__user"):
        notify(b.model.user, "badge_expiring", "Your Featured status expires soon", f"It expires on {b.expires_at:%d %b %Y}. Contact the agency to renew.", "/model/dashboard")
        b.expiry_reminder_sent = True
        b.save(update_fields=["expiry_reminder_sent"])


@shared_task(acks_late=True, reject_on_worker_lost=True)
def compress_intro(video_id):
    from talent.video import transcode
    transcode(video_id)
