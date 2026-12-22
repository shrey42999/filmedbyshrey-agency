from django.contrib.contenttypes.models import ContentType

from core.models import AuditLog


def client_ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    ip = (fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR")) or None
    return ip


def audit(actor, action, obj=None, changes=None, reason="", request=None):
    if getattr(request, "assisting_admin", None):
        actor = request.assisting_admin
        changes = {**(changes or {}), "assisted_account": str(request.user.pk)}
    kwargs = {}
    if obj is not None:
        kwargs["content_type"] = ContentType.objects.get_for_model(obj.__class__)
        kwargs["object_id"] = str(obj.pk)
        kwargs["object_repr"] = str(obj)[:200]
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    return AuditLog.objects.create(
        actor=actor, action=action, changes=changes or {}, reason=reason or "", ip_address=client_ip(request), **kwargs
    )
