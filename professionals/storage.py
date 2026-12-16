"""Private files: portfolio originals, voice recordings, test videos and qualification documents.

They live outside MEDIA_ROOT, so the public /media/ URL can never reach them. Every file is served by a view in
views_media.py after a permission check.
"""
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateStorage(FileSystemStorage):
    def __init__(self, **kwargs):
        kwargs.setdefault("location", settings.PRIVATE_MEDIA_ROOT)
        kwargs.setdefault("base_url", None)
        super().__init__(**kwargs)

    def url(self, name):  # there is no public URL: go through a view
        raise ValueError("Private files have no public URL.")


private_storage = PrivateStorage()
