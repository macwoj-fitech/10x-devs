"""
WSGI config for money_allocation project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'money_allocation.settings')

application = get_wsgi_application()

# Deliberately after get_wsgi_application(): that call runs django.setup(), so the app
# registry and settings are guaranteed ready here. manage.py commands (migrate, test,
# check, collectstatic) never import this module, so this cannot block `migrate` itself
# from fixing the drift it detects — only serving (gunicorn, runserver) is gated.
from ledger.admin_identity import check_admin_in_sync  # noqa: E402

check_admin_in_sync()
