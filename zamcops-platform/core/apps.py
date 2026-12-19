from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .roles import sync_roles

        post_migrate.connect(lambda **kw: sync_roles(), sender=self, dispatch_uid="core.sync_roles")
