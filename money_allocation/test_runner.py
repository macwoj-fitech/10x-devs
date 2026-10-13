"""Test runner that cannot be pointed at a remote database.

Django's runner creates and drops `test_<NAME>` without confirmation under --noinput, and the
production account holds DROP on its whole database. Local and CI both use 127.0.0.1, so only a
run carrying production credentials is refused.
"""

from django.core.exceptions import ImproperlyConfigured
from django.db import connections
from django.test.runner import DiscoverRunner
from django.test.utils import override_settings

ALLOWED_TEST_DB_HOSTS = {'127.0.0.1', '::1'}


class SafeDiscoverRunner(DiscoverRunner):
    # PBKDF2 made the suite take over a minute, which agents misread as a hang.
    _fast_hasher = override_settings(
        PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher']
    )

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._fast_hasher.enable()

    def teardown_test_environment(self, **kwargs):
        self._fast_hasher.disable()
        super().teardown_test_environment(**kwargs)

    def setup_databases(self, **kwargs):
        for alias in connections:
            host = connections[alias].settings_dict.get('HOST')
            if host not in ALLOWED_TEST_DB_HOSTS:
                raise ImproperlyConfigured(
                    f'Refusing to run tests against non-local database host {host!r}. '
                    f'Allowed hosts: {sorted(ALLOWED_TEST_DB_HOSTS)}.'
                )
        return super().setup_databases(**kwargs)
