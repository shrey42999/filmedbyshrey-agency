from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from core.models import ContactMessage, Notification, Report, SiteSettings
from core.notify import notify_agency
from portfolio.models import PortfolioPackage


class SubmitThrottle(SimpleRateThrottle):
    scope = "submit"

    def get_cache_key(self, request, view):
        ident = request.user.pk if request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class SiteConfigView(APIView):
    def get(self, request):
        s = SiteSettings.get()
        return Response(
            {
                "agency_name": s.agency_name,
                "tagline": s.tagline,
                "photography_partner": s.photography_partner,
                "support_email": s.support_email,
                "support_phone": s.support_phone,
                "whatsapp_number": s.whatsapp_number,
                "office_city": s.office_city,
                "hero_image": s.hero_image.url if s.hero_image else None,
                "hero_image_alt": s.hero_image_alt,
                "guest_access": "login",
                "price_visibility": s.price_visibility,
                "min_model_age": s.min_model_age,
                "featured_policy_text": s.featured_policy_text,
                "enquiry_ack_text": s.enquiry_ack_text,
                "portfolio_ack_text": s.portfolio_ack_text,
                "appearance_filter_enabled": s.appearance_filter_enabled,
                "packages_from_paise": PortfolioPackage.objects.filter(is_active=True).order_by("price_paise").values_list("price_paise", flat=True).first(),
            }
        )


class ContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactMessage
        fields = ["name", "email", "phone", "topic", "message"]
        extra_kwargs = {"message": {"max_length": 3000}}


class ContactView(APIView):
    throttle_classes = [SubmitThrottle]

    def post(self, request):
        s = ContactSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        msg = s.save()
        notify_agency("New contact message", f"Topic: {msg.get_topic_display()}", f"/staff/core/contactmessage/{msg.pk}/change/")
        return Response({"ok": True}, status=201)


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ["model_public_id", "media_id", "reason", "details", "reporter_email"]
        extra_kwargs = {"details": {"max_length": 2000}}


class ReportView(APIView):
    throttle_classes = [SubmitThrottle]

    def post(self, request):
        s = ReportSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        r = s.save(reporter=request.user if request.user.is_authenticated else None)
        notify_agency("New report / takedown request", f"Reason: {r.get_reason_display()} ({r.model_public_id})", f"/staff/core/report/{r.pk}/change/")
        return Response({"ok": True}, status=201)


class NotificationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        items = request.user.notifications.all()[:50]
        return Response([{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "is_read": n.is_read, "created_at": n.created_at} for n in items])

    def post(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        return Response({"ok": True})
