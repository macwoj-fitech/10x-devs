"""`manage.py check_admin_sync`: the init script's start_pre gate (see deploy runbook).

Runs check_admin_in_sync() as a one-shot command so a drifted admin account aborts
`rc-service restart` synchronously and loudly, before supervise-daemon ever spawns
gunicorn. Doing the same check inside wsgi.py alone is not enough in production: a
raise there happens inside the supervised worker, and supervise-daemon's unlimited
respawn (`--respawn-max 0`) turns it into a silent infinite crash loop instead of a
stopped service — `rc-service status` keeps saying "started" because the supervisor
process itself never dies, even though gunicorn never binds the port.
"""

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from ledger.admin_identity import check_admin_in_sync


class Command(BaseCommand):
    help = 'Fail fast and loud if the configured admin account is out of sync with the DB.'

    def handle(self, *args, **options):
        try:
            check_admin_in_sync()
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc
