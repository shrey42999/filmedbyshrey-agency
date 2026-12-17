import os
import uuid

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


class _SettingsStorage(FileSystemStorage):
    """File storage whose root is read from settings on every access (testable, env-driven)."""

    root_setting = ""
    url_setting = None

    def __init__(self):
        super().__init__()

    @property
    def base_location(self):
        return str(getattr(settings, self.root_setting))

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    @property
    def base_url(self):
        url = getattr(settings, self.url_setting) if self.url_setting else None
        return url

    @property
    def file_permissions_mode(self):
        return settings.FILE_UPLOAD_PERMISSIONS

    @property
    def directory_permissions_mode(self):
        return 0o750


class PrivateStorage(_SettingsStorage):
    root_setting = "PRIVATE_MEDIA_ROOT"

    def url(self, name):
        # Private files have no public URL; they're served through authorized views only.
        return "#private"


class PublicStorage(_SettingsStorage):
    root_setting = "PUBLIC_MEDIA_ROOT"
    url_setting = "PUBLIC_MEDIA_URL"

    # The web server runs as a different user and mounts only this public volume.
    @property
    def file_permissions_mode(self):
        return 0o644

    @property
    def directory_permissions_mode(self):
        return 0o755


_private = PrivateStorage()
_public = PublicStorage()


def private_storage():
    return _private


def public_storage():
    return _public


@deconstructible
class RandomName:
    """upload_to callable that discards the user's filename (no PII / handles leak via names)."""

    def __init__(self, prefix):
        self.prefix = prefix

    def __call__(self, instance, filename):
        ext = os.path.splitext(filename)[1].lower()[:8]
        return f"{self.prefix}/{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}{ext}"
