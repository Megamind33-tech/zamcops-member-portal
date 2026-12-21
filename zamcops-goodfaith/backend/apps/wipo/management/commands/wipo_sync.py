from django.core.management.base import BaseCommand, CommandError

from apps.wipo import sync
from apps.wipo.source import SourceError, open_source


class Command(BaseCommand):
    help = "Copy names and closed-distribution statements from WIPO Connect (read-only)."

    def handle(self, *a, **kw):
        try:
            src = open_source()
        except SourceError as e:
            raise CommandError(str(e))
        try:
            r = sync.run(src)
        finally:
            src.close()
        if not r.ok:
            raise CommandError(r.error)
        self.stdout.write(f"names={r.names} distributions={r.distributions} lines={r.lines} suggested={r.suggested}")
