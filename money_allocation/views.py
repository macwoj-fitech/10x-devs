"""Infrastructure endpoints for the project itself. Domain code belongs in a Django app."""

import logging

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

logger = logging.getLogger(__name__)


@never_cache
def healthz(request):
    """Liveness probe with a real database round-trip. Leaks nothing on failure."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except Exception:
        logger.exception('Health check failed: database unreachable')
        return JsonResponse({'status': 'error'}, status=503)
    return JsonResponse({'status': 'ok'})
