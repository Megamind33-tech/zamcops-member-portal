from django.apps import AppConfig


def _sync_roles(**kwargs):
    """A module function on purpose: signals keep only a weak reference, so a lambda is dropped
    (except with DEBUG on) and the officer roles are never created."""
    from .roles import sync_roles

    sync_roles()


class ZcoreConfig(AppConfig):
    name = "apps.zcore"
    label = "zcore"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(_sync_roles, sender=self, dispatch_uid="zcore.sync_roles")
