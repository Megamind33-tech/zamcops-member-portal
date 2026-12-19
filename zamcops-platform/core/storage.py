from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateStorage(FileSystemStorage):
    """Uploaded files kept outside any publicly served directory.

    `base_url` is None on purpose: there is no URL for these files. They are
    only ever streamed by a view that has checked who is asking. Swap this class
    for an S3/MinIO backend (django-storages is already a dependency of
    django-music-publisher) without touching callers.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(location=str(settings.PRIVATE_MEDIA_ROOT), base_url=None)

    def url(self, name):
        raise ValueError("Private files have no public URL; serve them through an authorised view.")


def private_storage():
    """Callable for FileField(storage=...): resolves STORAGES["private"] lazily."""
    from django.core.files.storage import storages

    return storages["private"]
