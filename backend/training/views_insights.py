"""The training page's visual analytics: the constellation, the cycling power
curve, the running explorer, triathlon balance, and the block time machine.

Every query starts from the signed-in athlete's own rows. The calculations
live in calendar.py, power_curve.py, running.py, triathlon.py, and blocks.py.
"""

from datetime import date, timedelta

from django.db.models import Count
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile

from . import blocks, calendar, effort, planning, power_curve, running, triathlon
from .models import Activity, FtpRecord
from .progress import local_date
from .views import settings_for


def _today(settings) -> date:
    return timezone.now().astimezone(settings.time_zone).date()


def _bad(field: str, message: str) -> Response:
    return Response({field: [message]}, status=status.HTTP_400_BAD_REQUEST)


def _summary(activity, key: str):
    summary = activity.analysis_summary or {}
    section = summary.get("power" if key in ("curve", "weighted") else "heart_rate") or {}
    return section.get(key)


def _curve(activity) -> dict[int, float]:
    return {int(k): v for k, v in (_summary(activity, "curve") or {}).items()}


class CalendarView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        today = _today(settings)
        threshold_hr = Profile.for_user(request.user).threshold_hr
        records = list(FtpRecord.objects.filter(owner=request.user))
        mine = Activity.objects.filter(owner=request.user, sport__in=effort.SPORT_WEIGHTS)
        # One day of slack on each side: local dates can differ from UTC dates.
        window = mine.filter(started_at__date__gte=today - timedelta(days=calendar.WINDOW_DAYS + 1),
                             started_at__date__lte=today + timedelta(days=1)).annotate(set_count=Count("sets"))
        scored = []
        for activity in window:
            day = local_date(activity, settings)
            ftp, _ = planning.ftp_on(records, day)
            scored.append((day, effort.session_effort(effort.SessionInput(
                activity.id, activity.sport, activity.name, day, activity.timer_seconds, activity.analysis_summary,
                ftp.watts if ftp else None, threshold_hr, activity.set_count))))
        all_days = [local_date(a, settings) for a in mine.only("started_at")]
        return Response(calendar.build_calendar(scored, all_days, settings, today))


class PowerCurveView(APIView):
    def get(self, request):
        range_key = request.query_params.get("range", "3m")
        compare = request.query_params.get("compare", "previous")
        if range_key not in power_curve.RANGES:
            return _bad("range", f"Choose one of: {', '.join(power_curve.RANGES)}.")
        if compare not in ("previous", "records"):
            return _bad("compare", "Choose previous or records.")
        settings = settings_for(request.user)
        rides = [
            power_curve.RideCurve(a.id, local_date(a, settings), a.name, _curve(a))
            for a in Activity.objects.filter(owner=request.user, sport="cycling", analysis_summary__isnull=False)
            .only("id", "name", "started_at", "analysis_summary")
        ]
        return Response(power_curve.build_power_curve([r for r in rides if r.curve], today=_today(settings),
                                                      range_key=range_key, compare=compare))


class RunningExplorerView(APIView):
    def get(self, request):
        range_key = request.query_params.get("range", "6m")
        if range_key not in running.RANGES:
            return _bad("range", f"Choose one of: {', '.join(running.RANGES)}.")
        settings = settings_for(request.user)
        runs = [
            running.Run(a.id, local_date(a, settings), a.name, a.distance_m, a.timer_seconds, a.elapsed_seconds,
                        _summary(a, "average"))
            for a in Activity.objects.filter(owner=request.user, sport="running")
        ]
        return Response(running.build_explorer(runs, today=_today(settings), range_key=range_key,
                                               unit=settings.distance_unit))


class TriathlonBalanceView(APIView):
    def get(self, request):
        range_key = request.query_params.get("range", "12w")
        if range_key not in triathlon.RANGES:
            return _bad("range", f"Choose one of: {', '.join(triathlon.RANGES)}.")
        settings = settings_for(request.user)
        legs = [
            triathlon.Leg(a.id, a.sport, local_date(a, settings), a.started_at, a.timer_seconds, a.elapsed_seconds,
                          a.distance_m, _summary(a, "weighted"), _summary(a, "average"),
                          str(a.multisport_group) if a.multisport_group else None)
            for a in Activity.objects.filter(owner=request.user, sport__in=triathlon.DISCIPLINES)
        ]
        return Response(triathlon.build_balance(legs, settings, today=_today(settings), range_key=range_key))


class BlockCompareView(APIView):
    def get(self, request):
        try:
            a = (date.fromisoformat(request.query_params["a_start"]), date.fromisoformat(request.query_params["a_end"]))
            b = (date.fromisoformat(request.query_params["b_start"]), date.fromisoformat(request.query_params["b_end"]))
        except (KeyError, ValueError):
            return _bad("blocks", "Give a_start, a_end, b_start, and b_end as YYYY-MM-DD.")
        if a[0] > a[1] or b[0] > b[1]:
            return _bad("blocks", "Each block has to start on or before its end.")
        if max((a[1] - a[0]).days, (b[1] - b[0]).days) > 400:
            return _bad("blocks", "Blocks can be at most about a year long.")
        settings = settings_for(request.user)
        activities = (Activity.objects.filter(owner=request.user, sport__in=blocks.SPORTS)
                      .annotate(set_count=Count("sets")))
        entries = [
            blocks.Entry(x.id, local_date(x, settings), x.sport, x.name, x.timer_seconds, x.distance_m,
                         _curve(x) if x.sport == "cycling" else {}, x.set_count)
            for x in activities
        ]
        return Response(blocks.compare_blocks(entries, a, b, distance_unit=settings.distance_unit,
                                              swim_unit=settings.swim_unit))
