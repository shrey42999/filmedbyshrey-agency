"""Private intro videos follow profile visibility. Only transcoded MP4 files can be played."""
import json
import logging
import math
import re
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.files import File
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from core.audit import audit
from core.permissions import IsClient, IsModel, has_perm
from talent.models import IntroVideo, ModelProfile
from talent.tasks import compress_intro

log = logging.getLogger(__name__)
INPUT = ["-protocol_whitelist", "file", "-f", "mov"]
# Older workers marked successful transcodes as pending. Both states are playable.
READY = ("pending", "approved")


def inspect(path):
    result = subprocess.run([
        "ffprobe", "-v", "error", *INPUT, "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height,duration:stream_disposition=attached_pic",
        "-of", "json", str(path),
    ], timeout=12, capture_output=True, check=True)
    info = json.loads(result.stdout)
    tracks = [s for s in info["streams"] if s["codec_type"] == "video" and not s["disposition"]["attached_pic"]]
    if len(tracks) != 1 or tracks[0]["codec_name"] not in ("h264", "hevc", "mpeg4", "av1", "vp9"):
        raise ValueError("Use a single MP4 or MOV video track.")
    v = tracks[0]
    if not 0 < v["width"] * v["height"] <= 4096 * 2160 or max(v["width"], v["height"]) > 4096:
        raise ValueError("Use a video up to 4K resolution.")
    for item in [info["format"], *info["streams"]]:
        if item is info["format"] or "duration" in item:
            duration = float(item["duration"])
            if not math.isfinite(duration) or duration > 60 or (item is info["format"] and duration <= 0):
                raise ValueError("Your intro must be 60 seconds or shorter.")
    return v


def fail(pk):
    with transaction.atomic():
        video = IntroVideo.objects.select_for_update().filter(pk=pk, state="processing").first()
        if video:
            source = video.file
            video.state, video.file = "failed", ""
            video.save()
            transaction.on_commit(lambda: source.delete(save=False), robust=True)


def enqueue(pk):
    try:
        compress_intro.delay(str(pk))
    except Exception:
        log.exception("Could not queue intro video %s", pk)
        fail(pk)


def transcode(pk, *, retry=False):
    video = IntroVideo.objects.filter(pk=pk, state="processing").first()
    if not video:
        return
    try:
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "intro.mp4"
            # Fit either orientation without stretching the image or upscaling.
            # Bound encoder buffering on the small server. A timeout gets one
            # lower-frame-rate attempt while the private input is still present.
            fps = 15 if retry else 24
            scale = ("scale=w='min(iw,if(gte(iw,ih),1280,720))':"
                     "h='min(ih,if(gte(iw,ih),720,1280))':"
                     f"force_original_aspect_ratio=decrease:force_divisible_by=2:flags=fast_bilinear,setsar=1,fps={fps}")
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-filter_threads", "1",
                "-threads", "1", *INPUT, "-i", video.file.path, "-map", "0:V:0", "-map", "0:a:0?",
                "-map_metadata", "-1", "-map_chapters", "-1", "-t", "60", "-vf", scale,
                "-c:v", "libx264", "-threads", "1", "-preset", "ultrafast", "-tune", "zerolatency",
                "-crf", "25",
                "-maxrate", "2200k", "-bufsize", "4400k", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ac", "2", "-b:a", "96k", "-movflags", "+faststart", str(output),
            ], check=True, timeout=300 if retry else 240, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            inspect(output)
            with transaction.atomic():
                row = IntroVideo.objects.select_for_update().filter(pk=pk, state="processing").first()
                if not row:
                    return
                with output.open("rb") as f:
                    row.file.save("intro.mp4", File(f), save=False)
                row.state = "approved"
                row.save()
                transaction.on_commit(lambda: video.file.delete(save=False), robust=True)
    except subprocess.TimeoutExpired:
        if not retry:
            log.warning("Retrying intro %s with reduced frame rate", pk)
            return transcode(pk, retry=True)
        log.exception("Intro %s timed out twice", pk)
        fail(pk)
    except Exception:
        log.exception("Failed to encode intro video %s", pk)
        fail(pk)


def payload(video):
    if not video:
        return None
    if video.state == "processing" and video.updated_at <= timezone.now() - timedelta(minutes=10):
        return {"state": "failed", "url": None}
    return {"state": video.state, "url": f"/api/v1/intro/{video.pk}" if video.state in READY else None}


class MyIntro(APIView):
    permission_classes = [IsModel]

    def get(self, request):
        return Response({"intro": payload(IntroVideo.objects.filter(model__user=request.user).first())})

    def post(self, request):
        files = request.FILES.getlist("file")
        if len(files) != 1 or sum(len(items) for _, items in request.FILES.lists()) != 1:
            return Response({"detail": "Choose exactly one intro video."}, status=400)
        upload = files[0]
        if request.data.get("consent") != "true":
            return Response({"detail": "Please confirm permission to share your intro."}, status=400)
        if Path(upload.name).suffix.lower() not in (".mp4", ".mov") or upload.size > 50 * 1024**2:
            return Response({"detail": "Choose an MP4 or MOV file up to 50 MB."}, status=400)
        try:
            with tempfile.NamedTemporaryFile() as f:
                for chunk in upload.chunks():
                    f.write(chunk)
                f.flush()
                inspect(f.name)
            upload.seek(0)
        except (KeyError, OSError, subprocess.SubprocessError, ValueError) as exc:
            detail = str(exc) if type(exc) is ValueError else "Cannot read this video. Try another MP4 or MOV."
            return Response({"detail": detail}, status=400)
        with transaction.atomic():
            profile = get_object_or_404(ModelProfile.objects.select_for_update(), user=request.user)
            current = IntroVideo.objects.select_for_update().filter(model=profile).first()
            if profile.status in ("suspended", "archived"):
                return Response({"detail": "This profile cannot be edited."}, status=403)
            if current and current.state == "processing" and current.updated_at > timezone.now() - timedelta(minutes=10):
                return Response({"detail": "Your intro is still processing."}, status=409)
            if current and current.state in READY and profile.status in ("submitted", "under_review"):
                return Response({"detail": "Wait for profile review before replacing your intro."}, status=409)
            if current:
                current.delete()
            video = IntroVideo.objects.create(model=profile, file=upload)
            audit(request.user, "intro:upload", video, request=request)
            transaction.on_commit(lambda: enqueue(video.pk))
        return Response({"intro": payload(video)}, status=202)

    @transaction.atomic
    def delete(self, request):
        profile = get_object_or_404(ModelProfile.objects.select_for_update(), user=request.user)
        video = get_object_or_404(IntroVideo, model=profile)
        audit(request.user, "intro:delete", video, request=request)
        video.delete()
        return Response(status=204)


def stream(file, header):
    size = file.size
    if not header:
        response = FileResponse(file.open("rb"), content_type="video/mp4")
    else:
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", header[:100])
        if not match or not any(match.groups()):
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
        a, b = match.groups()
        start = int(a) if a else max(0, size - int(b))
        end = min(int(b), size - 1) if a and b else size - 1
        if start > end:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})

        def chunks():
            with file.open("rb") as f:
                f.seek(start)
                remaining = end - start + 1
                while remaining:
                    block = f.read(min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    yield block

        response = StreamingHttpResponse(chunks(), status=206, content_type="video/mp4")
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
        response["Content-Length"] = end - start + 1
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = "private, no-store"
    response["Content-Disposition"] = 'inline; filename="intro.mp4"'
    return response


class PlayIntro(APIView):
    def get(self, request, pk):
        video = get_object_or_404(IntroVideo.objects.select_related("model"), pk=pk, state__in=READY)
        user = request.user
        if user.pk != video.model.user_id and not has_perm(user, "models_review"):
            if not (IsClient().has_permission(request, self)
                    and ModelProfile.objects.publicly_visible().filter(pk=video.model_id).exists()):
                raise Http404
        if not video.file or not video.file.storage.exists(video.file.name):
            raise Http404
        return stream(video.file, request.headers.get("Range"))
