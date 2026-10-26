from django.db import connection
from django.http import JsonResponse


class HealthCheckMiddleware:
    """Answers GET /healthz before any other middleware.

    Hosting platforms call this from inside their network, over plain HTTP and
    with an internal Host header, so it has to skip the HTTPS redirect and the
    ALLOWED_HOSTS check that every other URL goes through. It reveals nothing
    except whether the app can reach its database.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path != "/healthz" or request.method not in {"GET", "HEAD"}:
            return self.get_response(request)
        try:
            connection.ensure_connection()
        except Exception:  # noqa: BLE001 - any database failure means "not healthy"
            response = JsonResponse({"status": "database unavailable"}, status=503)
        else:
            response = JsonResponse({"status": "ok"})
        response["Cache-Control"] = "no-store"
        return response
