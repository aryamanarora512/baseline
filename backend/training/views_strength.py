"""Weightlifting: the exercise catalog, logging sessions, and progress per exercise.

A session is an Activity with sport "strength" and its sets, so it appears in
Activities, is deleted with DELETE /api/activities/{id}/, and is included in
the data export like any other activity.
"""

from collections import defaultdict
from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import strength
from .exercises import EXERCISES, LIBRARY_VERSION
from .importing import default_name
from .models import Activity, StrengthSet
from .progress import local_date
from .serializers import ActivitySerializer, StrengthSessionSerializer
from .views import settings_for


def exercise_sessions(user, settings, exercise: str | None = None) -> dict[str, list[strength.ExerciseSession]]:
    """The athlete's sets, grouped into one ExerciseSession per exercise per session."""
    sets = StrengthSet.objects.filter(activity__owner=user).select_related("activity").order_by(
        "activity__started_at", "position")
    if exercise is not None:
        sets = sets.filter(exercise=exercise)
    grouped: dict[tuple[str, int], list[StrengthSet]] = defaultdict(list)
    for logged in sets:
        grouped[(logged.exercise, logged.activity_id)].append(logged)
    out: dict[str, list[strength.ExerciseSession]] = defaultdict(list)
    for (key, _), rows in grouped.items():
        activity = rows[0].activity
        out[key].append(strength.ExerciseSession(
            activity_id=activity.id, started_at=activity.started_at, local_date=local_date(activity, settings),
            name=activity.name, sets=tuple(strength.LoggedSet(r.weight_kg, r.reps) for r in rows),
        ))
    return out


def _session_response(activity: Activity, settings, code=status.HTTP_200_OK) -> Response:
    activity = Activity.objects.prefetch_related("sets").get(pk=activity.pk)
    return Response(ActivitySerializer(activity, context={"settings": settings}).data, status=code)


class ExerciseCatalogView(APIView):
    """The catalog, with what the athlete did last time for each exercise (to prefill the dial)."""

    def get(self, request):
        settings = settings_for(request.user)
        sessions = exercise_sessions(request.user, settings)
        exercises = []
        for exercise in EXERCISES.values():
            entry = strength.exercise_info(exercise)
            last = sessions[exercise.key][-1] if sessions.get(exercise.key) else None
            entry["last"] = None if last is None else {
                "date": last.local_date.isoformat(),
                "label": f"{last.local_date:%b} {last.local_date.day}",
                "sets": [{"weight": round(strength.from_kg(s.weight_kg, settings.weight_unit), 2), "reps": s.reps,
                          "display": strength.set_label(s, exercise, settings.weight_unit)} for s in last.sets],
            }
            exercises.append(entry)
        return Response({"library_version": LIBRARY_VERSION, "weight_unit": settings.weight_unit, "exercises": exercises})


class StrengthSessionListView(APIView):
    def post(self, request):
        serializer = StrengthSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settings = settings_for(request.user)
        started_at = serializer.validated_data["started_at"]
        if started_at > timezone.now() + timedelta(minutes=5):
            return Response({"started_at": ["A session can't start in the future."]}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            activity = Activity(owner=request.user, sport=Activity.Sport.STRENGTH, source=Activity.Source.MANUAL,
                                name=default_name("strength", started_at, settings), started_at=started_at)
            serializer.save_to(activity)
        return _session_response(activity, settings, status.HTTP_201_CREATED)


class StrengthSessionDetailView(APIView):
    def put(self, request, pk):
        """Replace a session's date, name, notes, and every set."""
        activity = get_object_or_404(Activity, pk=pk, owner=request.user, sport=Activity.Sport.STRENGTH)
        serializer = StrengthSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settings = settings_for(request.user)
        with transaction.atomic():
            serializer.save_to(activity)
        return _session_response(activity, settings)


class StrengthProgressView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        return Response(strength.build_overview(exercise_sessions(request.user, settings), settings.weight_unit))


class ExerciseProgressView(APIView):
    def get(self, request, key):
        exercise = EXERCISES.get(key)
        if exercise is None:
            return Response({"detail": "That exercise isn't in the catalog."}, status=status.HTTP_404_NOT_FOUND)
        metric = strength.metric_for(exercise, request.query_params.get("metric"))
        if metric is None:
            return Response({"metric": ["That metric isn't available for this exercise."]}, status=status.HTTP_400_BAD_REQUEST)
        range_key = request.query_params.get("range", strength.DEFAULT_RANGE)
        if range_key not in strength.RANGES:
            return Response({"range": [f"Choose one of: {', '.join(strength.RANGES)}."]}, status=status.HTTP_400_BAD_REQUEST)
        settings = settings_for(request.user)
        sessions = exercise_sessions(request.user, settings, key).get(key, [])
        today = timezone.now().astimezone(settings.time_zone).date()
        return Response(strength.build_exercise_progress(exercise, sessions, metric, range_key, today, settings.weight_unit))
