"""Agency-managed casting calls. Never expose private model fields."""
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from casting.models import Gig, GigApplication
from core.audit import audit
from core.moderation import validate_no_contact
from core.permissions import IsClient, IsModel
from talent.models import IntroVideo, ModelProfile


class GigSerializer(serializers.ModelSerializer):
    brand = serializers.CharField(source="organization.name", read_only=True)
    is_open = serializers.SerializerMethodField()

    class Meta:
        model = Gig
        fields = ("id", "brand", "title", "city", "requirements", "budget", "shoot_date", "deadline", "is_open")

    def get_is_open(self, obj):
        return not obj.closed and obj.deadline >= timezone.localdate()

    def validate(self, data):
        for field in ("title", "city", "requirements", "budget"):
            validate_no_contact(data[field], field.capitalize())
        if data["deadline"] < timezone.localdate() or data["deadline"] > data["shoot_date"]:
            raise serializers.ValidationError("Choose a deadline from today through the shoot date.")
        return data


class BrandGigs(APIView):
    permission_classes = [IsClient]

    def get(self, request):
        visible = ModelProfile.objects.publicly_visible().values("pk")
        applications = GigApplication.objects.filter(model_id__in=visible).select_related("model")
        gigs = Gig.objects.filter(organization=request.user.organization).select_related("organization").prefetch_related(
            Prefetch("applications", queryset=applications)
        )
        return Response([{
            **GigSerializer(gig).data,
            "applicants": [a.model.public_id for a in gig.applications.all()],
        } for gig in gigs])

    @transaction.atomic
    def post(self, request):
        form = GigSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        gig = form.save(organization=request.user.organization)
        audit(request.user, "gig:create", gig, request=request)
        return Response(form.data, status=201)


class CloseGig(APIView):
    permission_classes = [IsClient]

    @transaction.atomic
    def post(self, request, pk):
        gig = get_object_or_404(Gig.objects.select_for_update(), pk=pk, organization=request.user.organization)
        gig.closed = True
        gig.save(update_fields=["closed", "updated_at"])
        audit(request.user, "gig:close", gig, request=request)
        return Response({"closed": True})


class ModelGigs(APIView):
    permission_classes = [IsModel]

    def get(self, request):
        mine = GigApplication.objects.filter(gig=OuterRef("pk"), model__user=request.user)
        gigs = Gig.objects.filter(organization__status="active").annotate(applied=Exists(mine)).filter(
            Q(closed=False, deadline__gte=timezone.localdate()) | Q(applied=True)
        ).select_related("organization")
        return Response([{**GigSerializer(g).data, "applied": g.applied} for g in gigs])


class Apply(APIView):
    permission_classes = [IsModel]

    @transaction.atomic
    def post(self, request, pk):
        gig = get_object_or_404(Gig.objects.select_for_update(), pk=pk, organization__status="active")
        if gig.closed or gig.deadline < timezone.localdate():
            return Response({"detail": "Applications have closed."}, status=409)
        model = get_object_or_404(ModelProfile, user=request.user)
        if not IntroVideo.objects.filter(model=model, state__in=("pending", "approved")).exists():
            return Response({"detail": "Add your intro video in Photos & video and wait for processing before applying."}, status=400)
        application, created = GigApplication.objects.get_or_create(gig=gig, model=model)
        if created:
            audit(request.user, "gig:apply", application, request=request)
        return Response({"applied": True}, status=201 if created else 200)
