"""Training zones: the athlete's FTP, threshold heart rate, and maximum heart rate,
the zones they produce, and ride markers showing how each is changing.

The settings themselves are edited where they already live: FTP through
/api/ftp/ (dated history), heart rates through PATCH /api/profile/.
"""

from datetime import timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile

from . import planning, thresholds
from .models import Activity, FtpRecord
from .progress import local_date
from .views import settings_for

SPORTS_FOR = {"ftp": ["cycling"], "threshold_hr": ["cycling"], "max_hr": ["cycling", "running"]}


def _today(settings):
    return timezone.now().astimezone(settings.time_zone).date()


class ThresholdsView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        profile = Profile.for_user(request.user)
        records = list(FtpRecord.objects.filter(owner=request.user))
        current, _ = planning.ftp_on(records, _today(settings))
        return Response({
            "ftp": planning.ftp_payload(current) if records else None,
            "threshold_hr": profile.threshold_hr,
            "max_hr": profile.max_hr,
            "hr_zones": thresholds.hr_zones(profile.threshold_hr, profile.max_hr),
            "power_zones": thresholds.power_zones(current.watts if current else None),
        })


class ThresholdTrendsView(APIView):
    def get(self, request, metric):
        if metric not in SPORTS_FOR:
            return Response({"detail": "Choose ftp, threshold_hr, or max_hr."}, status=status.HTTP_404_NOT_FOUND)
        range_key = request.query_params.get("range", thresholds.DEFAULT_RANGE)
        if range_key not in thresholds.RANGES:
            return Response({"range": [f"Choose one of: {', '.join(thresholds.RANGES)}."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            hr_target = int(request.query_params.get("hr", thresholds.POWER_AT_HR_DEFAULT))
        except ValueError:
            hr_target = 0
        if not 100 <= hr_target <= 200:
            return Response({"hr": ["Choose a heart rate between 100 and 200 bpm."]}, status=status.HTTP_400_BAD_REQUEST)

        settings = settings_for(request.user)
        today = _today(settings)
        profile = Profile.for_user(request.user)
        records = list(FtpRecord.objects.filter(owner=request.user))
        ftp, _ = planning.ftp_on(records, today)

        # Rides in the chosen range, plus the window the estimate looks at.
        days = max(thresholds.RANGES[range_key] or 0, thresholds.ESTIMATE_WINDOW_DAYS[metric])
        activities = Activity.objects.filter(owner=request.user, sport__in=SPORTS_FOR[metric], stream__isnull=False)
        if thresholds.RANGES[range_key] is not None:
            activities = activities.filter(started_at__date__gte=today - timedelta(days=days + 1))
        rides = [
            thresholds.Ride(activity_id=a.id, local_date=local_date(a, settings), name=a.name,
                            offsets=a.stream.offsets, power=a.stream.power, heart_rate=a.stream.heart_rate)
            for a in activities.select_related("stream")
        ]
        current = {"ftp": ftp.watts if ftp else None, "threshold_hr": profile.threshold_hr, "max_hr": profile.max_hr}[metric]
        payload = thresholds.build_trends(metric, rides, range_key=range_key, today=today, hr_target=hr_target,
                                          threshold_hr=profile.threshold_hr, current=current)
        payload["current"] = current
        payload["setting_history"] = (
            [{"date": r.effective_date.isoformat(), "value": r.watts}
             for r in sorted(records, key=lambda r: (r.effective_date, r.created_at))] if metric == "ftp" else []
        )
        payload["zones"] = (thresholds.power_zones(current) if metric == "ftp"
                            else thresholds.hr_zones(profile.threshold_hr, profile.max_hr))
        return Response(payload)
