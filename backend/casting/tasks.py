import logging

import httpx
from celery import shared_task
from django.conf import settings
from django.db import transaction
from pywa import WhatsApp
from pywa.errors import WhatsAppError
from pywa.types.templates import BodyText, TemplateLanguage

from casting.models import CampaignEnquiry

log = logging.getLogger(__name__)


def queue_enquiry_alert(enquiry_id):
    def enqueue():
        send_enquiry_alert.delay(str(enquiry_id))

    if settings.WHATSAPP_ALERT_MODE != "off":
        # A failed broker connection must not turn a saved enquiry into a failed form.
        transaction.on_commit(enqueue, robust=True)


def alert_fields(enquiry):
    model_ids = list(enquiry.models.order_by("pk").values_list("model__public_id", flat=True))
    models = ", ".join(model_ids[:10]) or "General enquiry"
    if len(model_ids) > 10:
        models += f" (+{len(model_ids) - 10} more)"
    brand = " ".join(enquiry.organization.name.split()) or "Brand"
    url = f"{settings.SITE_URL}/staff/casting/campaignenquiry/{enquiry.pk}/change/"
    return enquiry.reference, brand, models, url


@shared_task(bind=True, max_retries=3, ignore_result=True)
def send_enquiry_alert(self, enquiry_id):
    mode = settings.WHATSAPP_ALERT_MODE
    if mode == "off":
        return
    recipient = settings.WHATSAPP_ALERT_TO
    if (mode not in ("session", "template") or not settings.WHATSAPP_ACCESS_TOKEN
            or not settings.WHATSAPP_PHONE_ID.isdigit() or not recipient.isdigit()
            or not 8 <= len(recipient) <= 15 or (mode == "template" and not settings.WHATSAPP_TEMPLATE)):
        raise ValueError("Check WhatsApp booking alert configuration")
    enquiry = CampaignEnquiry.objects.select_related("organization").get(pk=enquiry_id)
    fields = alert_fields(enquiry)
    try:
        with httpx.Client(timeout=10) as session:
            wa = WhatsApp(phone_id=settings.WHATSAPP_PHONE_ID, token=settings.WHATSAPP_ACCESS_TOKEN, session=session)
            if mode == "template":
                wa.send_template(
                    to=recipient, name=settings.WHATSAPP_TEMPLATE,
                    language=TemplateLanguage.ENGLISH_US, params=[BodyText.params(*fields)],
                )
            else:
                reference, brand, models, url = fields
                wa.send_message(
                    to=recipient,
                    text=f"New booking enquiry {reference}\nBrand: {brand}\nModels: {models}\nReview: {url}",
                )
    except WhatsAppError as exc:
        error = RuntimeError(f"WhatsApp rejected enquiry {enquiry.reference} (code {exc.code})")
        if exc.is_transient or exc.code in (4, 130429, 131056):
            raise self.retry(exc=error, countdown=60 * 2**self.request.retries) from None
        raise error from None
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise self.retry(exc=RuntimeError("WhatsApp connection failed"), countdown=60 * 2**self.request.retries) from None
    log.info("WhatsApp accepted alert for %s", enquiry.reference)
