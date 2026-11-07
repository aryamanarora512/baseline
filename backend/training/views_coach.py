"""The weekly schedule, the next session, the per-sport overview, and the
cycling power trend. Every query starts from the signed-in athlete's own rows.
"""

from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile

from . import cycling_trend, effort, next_workout, overview, plan_service, planning, running, schedule, strength
from .exercises import EXERCISES
from .models import Activity, FtpRecord, WeeklySession
from .progress import local_date, pool_context
from .views import settings_for
from .views_strength import exercise_sessions
from .workouts import WORKOUTS

MAX_PER_DAY = 4


def _today(settings):
    return timezone.now().astimezone(settings.time_zone).date()


def _template(user) -> list[schedule.Planned]:
    return [schedule.Planned(s.weekday, s.position, s.sport, s.focus, s.minutes, s.time_of_day)
            for s in WeeklySession.objects.filter(owner=user)]


def _upcoming(user, today, done_today) -> list[tuple]:
    """The next sessions: from the active plan when there is one, otherwise the usual week."""
    from_plan = plan_service.upcoming_planned(user, today, done_today)
    return from_plan if from_plan is not None else schedule.upcoming(_template(user), today, done_today)


def _template_payload(user) -> dict:
    sessions = list(WeeklySession.objects.filter(owner=user))
    return {
        "days": [{
            "weekday": day, "name": schedule.WEEKDAYS[day],
            "sessions": [{"sport": s.sport, "focus": s.focus, "focus_label": schedule.FOCUS_LABELS[s.focus],
                          "minutes": s.minutes, "time_of_day": s.time_of_day, "title": schedule.title(
                              schedule.Planned(s.weekday, s.position, s.sport, s.focus, s.minutes, s.time_of_day))}
                         for s in sessions if s.weekday == day],
        } for day in range(7)],
        "focuses": [{"key": k, "label": v} for k, v in schedule.FOCUS_LABELS.items()],
        "sports": list(schedule.SPORTS),
    }


class SessionInput(serializers.Serializer):
    sport = serializers.ChoiceField(choices=schedule.SPORTS)
    focus = serializers.ChoiceField(choices=WeeklySession.Focus.choices)
    minutes = serializers.IntegerField(min_value=5, max_value=600, required=False, allow_null=True)
    time_of_day = serializers.ChoiceField(choices=WeeklySession.TimeOfDay.choices, required=False, default="")


class DayInput(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    sessions = serializers.ListField(child=SessionInput(), max_length=MAX_PER_DAY)


class WeekInput(serializers.Serializer):
    days = serializers.ListField(child=DayInput(), max_length=7)


class WeeklyScheduleView(APIView):
    def get(self, request):
        return Response(_template_payload(request.user))

    def put(self, request):
        """Replace the whole week."""
        serializer = WeekInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        days = serializer.validated_data["days"]
        if len({d["weekday"] for d in days}) != len(days):
            return Response({"days": ["Each weekday can appear only once."]}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            WeeklySession.objects.filter(owner=request.user).delete()
            WeeklySession.objects.bulk_create([
                WeeklySession(owner=request.user, weekday=day["weekday"], position=i, **session)
                for day in days for i, session in enumerate(day["sessions"])
            ])
        return Response(_template_payload(request.user))


def _context(user, settings, today, *, sport: str | None = None) -> overview.Context:
    """The facts the overview and next session read. `sport` limits the extra work to one sport."""
    profile = Profile.for_user(user)
    records = list(FtpRecord.objects.filter(owner=user))
    since = today - timedelta(days=60)
    sessions = []
    for a in Activity.objects.filter(owner=user, sport__in=schedule.SPORTS, started_at__date__gte=since).annotate(set_count=Count("sets")):
        day = local_date(a, settings)
        ftp, _ = planning.ftp_on(records, day)
        power = (a.analysis_summary or {}).get("power") or {}
        rank = None
        if a.sport == "running":
            rank = effort.session_effort(effort.SessionInput(a.id, a.sport, a.name, day, a.timer_seconds, a.analysis_summary,
                                                             None, profile.threshold_hr))["intensity_rank"]
        context = pool_context(a) if a.sport == "swimming" else None
        sessions.append(overview.Session(
            day, a.sport, minutes=a.timer_seconds / 60 if a.timer_seconds else None, distance_m=a.distance_m,
            avg_power=power.get("average"), power_seconds=power.get("known_s"), intensity_rank=rank,
            active_swim_s=a.active_swim_seconds, pace_distance_m=a.pace_distance_m, pool=context[0] if context else None))

    done_today = Counter(s.sport for s in sessions if s.local_date == today)
    upcoming = _upcoming(user, today, done_today)
    next_by_sport: dict[str, overview.NextUp] = {}
    for day, planned in upcoming:
        next_by_sport.setdefault(planned.sport, overview.NextUp(
            schedule.payload(day, planned, today)["when"], schedule.title(planned), planned.focus))

    current_ftp, _ = planning.ftp_on(records, today)
    ctx = overview.Context(today=today, sessions=sessions, distance_unit=settings.distance_unit,
                           swim_unit=settings.swim_unit, weight_unit=settings.weight_unit,
                           next_session=next_by_sport, ftp_set=bool(records),
                           ftp=current_ftp.watts if current_ftp else None, threshold_hr=profile.threshold_hr)
    if sport in (None, "cycling") and records:
        decision = next_workout.recommend(planning.ride_facts(user, settings, today), today)
        workout = WORKOUTS[decision.workout_key]
        ctx.ride_suggestion = (workout.name, overview.RULE_REASONS.get(decision.rule_id, ""),
                               workout.category in next_workout.HARD | {"sweet_spot"})
    if sport in (None, "strength"):
        unit = settings.weight_unit
        lifts = exercise_sessions(user, settings)
        ctx.records = sorted(
            (event for key, items in lifts.items() if key in EXERCISES
             for event in strength.record_timeline(EXERCISES[key], items, unit)),
            key=lambda event: event["date"], reverse=True)
        ctx.lift_target = strength.next_lift_target(lifts, today, unit)
    if sport in (None, "running"):
        runs = [running.Run(a.id, local_date(a, settings), a.name, a.distance_m, a.timer_seconds, a.elapsed_seconds,
                            ((a.analysis_summary or {}).get("heart_rate") or {}).get("average"))
                for a in Activity.objects.filter(owner=user, sport="running")]
        ctx.pace_comparison = running.build_explorer(runs, today=today, range_key="6m", unit=settings.distance_unit)["comparison"]
    return ctx


class OverviewView(APIView):
    def get(self, request, sport):
        if sport not in overview.WRITERS:
            return Response({"detail": "No overview for that sport."}, status=status.HTTP_404_NOT_FOUND)
        settings = settings_for(request.user)
        today = _today(settings)
        ctx = _context(request.user, settings, today, sport=sport)
        return Response({"sport": sport, "sentences": overview.WRITERS[sport](ctx),
                         "basis": "Written by Baseline's rules from your last 8 weeks.",
                         "calculation_version": overview.CALCULATION_VERSION})


class NextSessionView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        today = _today(settings)
        has_schedule = WeeklySession.objects.filter(owner=request.user).exists() or plan_service.active_plan(request.user)
        if not has_schedule:
            return Response({"status": "no_schedule", "session": None,
                             "message": "Set up your usual week and your next session will show here."})
        ctx = _context(request.user, settings, today)
        done_today = Counter(s.sport for s in ctx.sessions if s.local_date == today)
        upcoming = _upcoming(request.user, today, done_today)
        if not upcoming:
            return Response({"status": "empty", "session": None, "message": "Nothing is scheduled in the next week."})
        day, planned = upcoming[0]
        session = schedule.payload(day, planned, today)
        # Only said when it isn't today, so the card can't read as today's session.
        session["day_label"] = None if day == today else schedule.when(day, today)
        session["target"] = overview.card_target(ctx, planned.sport)
        session["suggests_workout"] = planned.sport == "cycling" and ctx.ride_suggestion is not None
        return Response({"status": "ready", "session": session, "calculation_version": schedule.CALCULATION_VERSION})


class PowerTrendView(APIView):
    def get(self, request):
        range_key = request.query_params.get("range", "6m")
        if range_key not in cycling_trend.RANGE_WEEKS:
            return Response({"range": [f"Choose one of: {', '.join(cycling_trend.RANGE_WEEKS)}."]}, status=status.HTTP_400_BAD_REQUEST)
        settings = settings_for(request.user)
        today = _today(settings)
        threshold_hr = Profile.for_user(request.user).threshold_hr
        records = list(FtpRecord.objects.filter(owner=request.user))
        rides = []
        for a in Activity.objects.filter(owner=request.user, sport="cycling"):
            day = local_date(a, settings)
            summary = a.analysis_summary or {}
            power = summary.get("power") or {}
            category = "unknown"
            if (today - day).days < 28:  # only the tips look at how hard a ride was
                ftp, _ = planning.ftp_on(records, day)
                category = next_workout.classify(summary, ftp.watts if ftp else None, threshold_hr, a.timer_seconds)[0]
            rides.append(cycling_trend.Ride(
                a.id, day, a.name, a.timer_seconds / 60 if a.timer_seconds else None, (power.get("curve") or {}).get("1200"),
                power.get("weighted"), power.get("known_s"), cycling_trend.parse_power_by_hr(summary), category))
        history = [(r.effective_date, r.watts, r.get_source_display())
                   for r in sorted(records, key=lambda r: (r.effective_date, r.created_at))]
        return Response(cycling_trend.build_trend(rides, today=today, range_key=range_key, week_start=settings.week_start,
                                                  threshold_hr=threshold_hr, ftp_history=history))
