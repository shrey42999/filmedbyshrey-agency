from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps


def web_copy(file):
    """Create a web rendition without storing the original's GPS or camera metadata."""
    try:
        file.seek(0)
        with Image.open(file, formats=["JPEG", "PNG", "WEBP"]) as source:
            source.draft("RGB", (3200, 3200))
            source.thumbnail((3200, 3200), Image.Resampling.LANCZOS)
            photo = ImageOps.exif_transpose(source).convert("RGB")
            out = BytesIO()
            photo.save(out, "WEBP", quality=95)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError("Choose a readable JPEG, PNG or WebP within safe pixel dimensions.") from exc
    file.seek(0)
    return ContentFile(out.getvalue(), name="work.webp")
