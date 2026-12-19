from django.apps import AppConfig


class ZcoreConfig(AppConfig):
    name = "apps.zcore"
    label = "zcore"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .roles import sync_roles

        post_migrate.connect(lambda **kw: sync_roles(), sender=self, dispatch_uid="zcore.sync_roles")
