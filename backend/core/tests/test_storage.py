import stat
import tempfile
from pathlib import Path

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

from core.storage import PrivateStorage, PublicStorage


class StoragePermissionsTests(SimpleTestCase):
    def test_public_images_readable_by_web_server_private_images_restricted(self):
        with tempfile.TemporaryDirectory() as root:
            with override_settings(
                PRIVATE_MEDIA_ROOT=f"{root}/private",
                PUBLIC_MEDIA_ROOT=f"{root}/public",
                PUBLIC_MEDIA_URL="/media/public/",
                FILE_UPLOAD_PERMISSIONS=0o640,
            ):
                for storage, file_mode, directory_mode in (
                    (PublicStorage(), 0o644, 0o755),
                    (PrivateStorage(), 0o640, 0o750),
                ):
                    name = storage.save("images/nested/photo.webp", ContentFile(b"test"))
                    path = Path(storage.path(name))
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), file_mode)
                    for directory in (path.parent, path.parent.parent, Path(storage.location)):
                        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), directory_mode)
