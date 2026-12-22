import fcntl
import shutil
import time
from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import audit
from core.permissions import IsStaffVerified
from portfolio.admin import PackageForm
from portfolio.models import PortfolioPackage, PortfolioPage, ShootCategory, ShootPhoto
from portfolio.photos import web_copy
from portfolio.views import PackageListView


def require(user, *names):
    if not user.has_perms(["portfolio." + name for name in names]):
        raise PermissionDenied


def error(message):
    return Response({"detail": message}, status=400)


class Editor(APIView):
    permission_classes = [IsStaffVerified]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require(request.user, "change_portfoliopackage", "change_shootcategory", "change_shootphoto")

    def get(self, request):
        return PackageListView().get(request)

    @transaction.atomic
    def post(self, request):
        data = request.data
        op = data.get("op")
        try:
            if op == "upload":
                require(request.user, "add_shootphoto")
                return self.upload(request)
            if op in ("order", "package_order", "category_order"):
                ids = data.get("ids")
                model = {"order": ShootPhoto, "package_order": PortfolioPackage,
                         "category_order": ShootCategory}[op]
                query = model.objects.select_for_update().filter(is_active=True)
                if model is ShootPhoto:
                    query = query.filter(rights_confirmed=True, category__is_active=True)
                rows = list(query.order_by("pk"))
                if not isinstance(ids, list) or not all(type(i) is int for i in ids) or sorted(ids) != [r.pk for r in rows]:
                    return error("Portfolio changed. Refresh and try again.")
                positions = {key: i for i, key in enumerate(ids)}
                for row in rows:
                    row.sort_order = positions[row.pk]
                model.objects.bulk_update(rows, ["sort_order"])
                obj = None
            elif op == "hide":
                obj = get_object_or_404(ShootPhoto, pk=int(data["id"]))
                obj.is_active = False
                obj.save(update_fields=["is_active"])
            elif op == "category":
                name = data["name"].strip()
                if data.get("id"):
                    obj = get_object_or_404(ShootCategory, pk=int(data["id"]))
                else:
                    require(request.user, "add_shootcategory")
                    obj = ShootCategory(sort_order=(ShootCategory.objects.aggregate(n=Max("sort_order"))["n"] or 0) + 1)
                obj.name = name
                obj.full_clean()
                obj.save()
            elif op == "page":
                require(request.user, "change_portfoliopage")
                obj = get_object_or_404(PortfolioPage)
                obj.title = data["title"]
                obj.introduction = data["introduction"]
                obj.gallery_title = data["gallery_title"]
                obj.full_clean()
                obj.save()
            elif op == "package":
                if data.get("id"):
                    obj = get_object_or_404(PortfolioPackage.objects.select_for_update(), pk=int(data["id"]))
                else:
                    require(request.user, "add_portfoliopackage")
                    obj = PortfolioPackage(slug=slugify(data["name"])[:90] or str(time.time_ns()),
                                           sort_order=(PortfolioPackage.objects.aggregate(n=Max("sort_order"))["n"] or 0) + 1)
                values = {key: data.get(key) for key in ("number", "name", "summary", "price_paise", "edited_photos",
                          "reels", "makeup", "dress_jewellery", "terms", "is_highlighted", "inclusions", "exclusions")}
                values.update(slug=obj.slug, is_active=True, sort_order=obj.sort_order,
                              featured_eligible=obj.featured_eligible, featured_validity_days=obj.featured_validity_days)
                form = PackageForm(values, instance=obj)
                if not form.is_valid():
                    return error(form.errors.as_text())
                obj = form.save()
            else:
                return error("Unknown portfolio action.")
        except ValidationError as exc:
            return error(" ".join(exc.messages))
        except (KeyError, TypeError, ValueError, AttributeError):
            return error("Check the submitted fields.")
        audit(request.user, "portfolio:" + op, obj, request=request)
        return self.get(request)

    def upload(self, request):
        data = request.data
        if data.get("rights") != "yes":
            return error("Confirm permission to publish.")
        category = get_object_or_404(ShootCategory, pk=int(data["category"]), is_active=True)
        folder = Path(settings.PRIVATE_MEDIA_ROOT) / "incoming" / str(request.user.pk)
        folder.mkdir(parents=True, exist_ok=True)
        offset = int(data["offset"])
        if offset == 0:
            for old in folder.glob("*.part"):
                if old.stat().st_mtime < time.time() - 86400:
                    old.unlink(missing_ok=True)
        part = folder / (str(UUID(data["upload"])) + ".part")
        chunk = request.FILES["file"]
        if shutil.disk_usage(folder).free < 512 * 1024**2 + chunk.size:
            return error("Server storage is low. Free space before uploading.")
        with part.open("a+b") as fp:
            fcntl.flock(fp, fcntl.LOCK_EX)
            fp.seek(0, 2)
            if fp.tell() != offset:
                return error("Upload interrupted. Please select the photo again.")
            for block in chunk.chunks():
                fp.write(block)
            if data["last"] != "yes":
                return Response({"received": fp.tell()})
            try:
                copy = web_copy(fp)
                position = (ShootPhoto.objects.aggregate(n=Max("sort_order"))["n"] or 0) + 1
                obj = ShootPhoto(category=category, image=copy, sort_order=position, rights_confirmed=True)
                obj.original.name = f"work-originals/{UUID(data['upload'])}-{time.time_ns()}.original"
                destination = Path(obj.original.path)
                destination.parent.mkdir(exist_ok=True, parents=True)
                part.rename(destination)
                obj.save()
                audit(request.user, "portfolio:upload", obj, request=request)
            finally:
                part.unlink(missing_ok=True)
        return self.get(request)
