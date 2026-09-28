"""Test runner that cannot be pointed at a remote database.

Django's runner creates and drops `test_<NAME>` without confirmation under --noinput, and the
production account holds DROP on its whole database. Local and CI both use 127.0.0.1, so only a
run carrying production credentials is refused.
"""

from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.test.runner import DiscoverRunner

ALLOWED_TEST_DB_HOSTS = {'127.0.0.1', '::1'}


class SafeDiscoverRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        for alias in connections:
            host = connections[alias].settings_dict.get('HOST')
            if host not in ALLOWED_TEST_DB_HOSTS:
                raise ImproperlyConfigured(
                    f'Refusing to run tests against non-local database host {host!r}. '
                    f'Allowed hosts: {sorted(ALLOWED_TEST_DB_HOSTS)}.'
                )
        return super().setup_databases(**kwargs)
