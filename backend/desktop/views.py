import hmac
import os

from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import validate_time_zone
from accounts.views import signed_in_response
from django.core.exceptions import ValidationError

from .sample import sample_athlete


class FromTheApp(BasePermission):
    """The app that started this server, proved by the secret it made for this launch."""

    def has_permission(self, request, view) -> bool:
        secret = os.environ.get("BASELINE_DESKTOP_SECRET", "")
        return bool(secret) and hmac.compare_digest(request.headers.get("X-Baseline-Launch", ""), secret)


class SampleAthleteView(APIView):
    authentication_classes = []
    permission_classes = [FromTheApp]

    def post(self, request):
        zone = str(request.data.get("time_zone") or "UTC")
        try:
            validate_time_zone(zone)
        except ValidationError:
            zone = "UTC"
        return signed_in_response(sample_athlete(zone))
