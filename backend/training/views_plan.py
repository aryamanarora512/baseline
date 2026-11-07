"""Goals and availability, the training plan, and Today."""

from datetime import date

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile
from coach import service as coach_service

from . import overview, plan_service, plan_templates
from .models import PlannedSession, TrainingGoal, TrainingSetup, WeeklySession
from .views import settings_for
from .views_coach import _context, _today


class GoalInput(serializers.Serializer):
    sport = serializers.ChoiceField(choices=plan_templates.PLANNABLE_SPORTS)
    role = serializers.ChoiceField(choices=TrainingGoal.Role.choices)
    kind = serializers.ChoiceField(choices=TrainingGoal.Kind.choices, required=False, allow_blank=True, default="")
    target_date = serializers.DateField(required=False, allow_null=True, default=None)


class DayInput(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=0, max_value=6)
    time_of_day = serializers.ChoiceField(choices=WeeklySession.TimeOfDay.choices, required=False, allow_blank=True, default="")


class SetupInput(serializers.Serializer):
    goals = serializers.ListField(child=GoalInput(), min_length=1, max_length=len(plan_templates.PLANNABLE_SPORTS))
    experience = serializers.ChoiceField(choices=TrainingSetup.Experience.choices)
    recent_sessions_per_week = serializers.IntegerField(min_value=0, max_value=21, required=False, allow_null=True, default=None)
    weekly_minutes = serializers.IntegerField(min_value=30, max_value=1500)
    longest_session_minutes = serializers.IntegerField(min_value=30, max_value=600, required=False, allow_null=True, default=None)
    equipment = serializers.ChoiceField(choices=TrainingSetup.Equipment.choices, required=False, default=TrainingSetup.Equipment.FULL_GYM)
    days = serializers.ListField(child=DayInput(), min_length=1, max_length=7)

    def validate_goals(self, goals):
        sports = [g["sport"] for g in goals]
        if len(set(sports)) != len(sports):
            raise serializers.ValidationError("Each sport can have one goal.")
        roles = [g["role"] for g in goals]
        if roles.count(TrainingGoal.Role.PRIMARY) != 1:
            raise serializers.ValidationError("Choose one main goal.")
        if roles.count(TrainingGoal.Role.SECONDARY) > 1:
            raise serializers.ValidationError("Choose at most one secondary goal.")
        for goal in goals:
            if goal["role"] == TrainingGoal.Role.MAINTAIN:
                goal["kind"] = ""
            elif goal["kind"] not in plan_service.GOAL_KINDS[goal["sport"]]:
                raise serializers.ValidationError(f"That isn't a goal for {goal['sport']}.")
        return goals

    def validate_days(self, days):
        if len({d["weekday"] for d in days}) != len(days):
            raise serializers.ValidationError("Each weekday can appear only once.")
        return days


class TrainingSetupView(APIView):
    def get(self, request):
        return Response(plan_service.setup_payload(request.user))

    def put(self, request):
        serializer = SetupInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan_service.save_setup(request.user, serializer.validated_data)
        return Response(plan_service.setup_payload(request.user))


class PlanProposalView(APIView):
    """What a new plan would look like. Reads only: nothing is saved until the athlete accepts it."""

    def get(self, request):
        settings = settings_for(request.user)
        return Response(plan_service.proposal_payload(request.user, settings, _today(settings)))


class PlanView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        start = request.query_params.get("start")
        try:
            start_day = date.fromisoformat(start) if start else None
        except ValueError:
            return Response({"start": ["Use a date like 2026-11-02."]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({**plan_service.week_payload(request.user, settings, _today(settings), start_day),
                         "last_change": coach_service.last_change(request.user)})

    def post(self, request):
        settings = settings_for(request.user)
        today = _today(settings)
        try:
            plan_service.commit_plan(request.user, today, settings.week_start)
        except plan_service.PlanNotPossible as problem:
            return Response({"detail": problem.message}, status=status.HTTP_409_CONFLICT)
        return Response(plan_service.week_payload(request.user, settings, today, None), status=status.HTTP_201_CREATED)


class SessionStatusInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=PlannedSession.Status.choices)


class PlanSessionStatusView(APIView):
    """Mark a session done or skipped, or undo that. This only records what the
    athlete said; it never creates an activity."""

    def post(self, request, pk):
        session = get_object_or_404(PlannedSession, pk=pk, owner=request.user)
        serializer = SessionStatusInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        session.status = serializer.validated_data["status"]
        session.status_changed_at = timezone.now()
        session.save(update_fields=["status", "status_changed_at"])
        settings = settings_for(request.user)
        today = _today(settings)
        facts = plan_service.Facts(request.user, settings, today, session.date, session.date)
        return Response(plan_service.session_payload(session, facts))


def _greeting(user, settings) -> str:
    hour = timezone.now().astimezone(settings.time_zone).hour
    part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
    name = Profile.for_user(user).display_name.split(" ")[0]
    return f"Good {part}, {name}" if name else f"Good {part}"


def _observation(user, settings, today, sport: str | None) -> dict | None:
    """One short, real observation: the first sentence of that sport's overview.
    None when there is no recent training to speak about."""
    if sport not in overview.WRITERS:
        return None
    ctx = _context(user, settings, today, sport=sport)
    if not any(s.sport == sport and (today - s.local_date) <= overview.PERIOD for s in ctx.sessions):
        return None
    sentences = overview.WRITERS[sport](ctx)
    return {"sport": sport, "text": sentences[0], "calculation_version": overview.CALCULATION_VERSION} if sentences else None


class GoalProgressView(APIView):
    """Am I moving toward my goals?"""

    def get(self, request):
        settings = settings_for(request.user)
        return Response(plan_service.goals_payload(request.user, settings, _today(settings)))


class TodayView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        today = _today(settings)
        state = plan_service.today_sessions(request.user, settings, today)
        sport = None
        if state["sessions"]:
            sport = state["sessions"][0]["sport"]
        elif state["upcoming"]:
            sport = state["upcoming"][0]["sport"]
        return Response({
            "date": today.isoformat(), "greeting": _greeting(request.user, settings), **state,
            "observation": _observation(request.user, settings, today, sport),
        })
