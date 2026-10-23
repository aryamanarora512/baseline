"""Ride analysis, training zones (FTP and threshold heart rate), the next-workout
recommendation, and the athlete's schedule. Every query is scoped to the
signed-in athlete."""

from datetime import date

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile

from . import next_workout, planning
from .models import Activity, FtpRecord, PlannedWorkout, Recommendation
from .views import settings_for
from .workouts import WORKOUTS, payload


def _today(user) -> date:
    return timezone.now().astimezone(settings_for(user).time_zone).date()


class AnalysisView(APIView):
    def get(self, request, pk):
        activity = get_object_or_404(Activity.objects.select_related("stream"), pk=pk, owner=request.user)
        return Response(planning.analysis_payload(
            activity, settings_for(request.user), list(FtpRecord.objects.filter(owner=request.user)),
            Profile.for_user(request.user).threshold_hr,
        ))


class FtpSerializer(serializers.Serializer):
    watts = serializers.IntegerField(min_value=50, max_value=600)
    effective_date = serializers.DateField(required=False)
    source = serializers.ChoiceField(choices=FtpRecord.Source.choices, required=False, default=FtpRecord.Source.ENTERED)
    note = serializers.CharField(max_length=140, required=False, allow_blank=True)


class FtpView(APIView):
    def get(self, request):
        records = list(FtpRecord.objects.filter(owner=request.user))
        current, _ = planning.ftp_on(records, _today(request.user))
        return Response({"current": planning.ftp_payload(current) if records else None,
                         "history": [planning.ftp_payload(r) for r in records]})

    def post(self, request):
        serializer = FtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        record = FtpRecord.objects.create(
            owner=request.user, watts=data["watts"], effective_date=data.get("effective_date") or _today(request.user),
            source=data["source"], note=data.get("note", ""),
        )
        return Response(planning.ftp_payload(record), status=status.HTTP_201_CREATED)


class FtpDetailView(APIView):
    def delete(self, request, pk):
        get_object_or_404(FtpRecord, pk=pk, owner=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _planned_payload(item: PlannedWorkout, ftp: int | None, today: date) -> dict:
    workout = WORKOUTS.get(item.workout_key)
    delta = (item.date - today).days
    when = "Today" if delta == 0 else "Tomorrow" if delta == 1 else f"{item.date:%A}, {item.date:%b} {item.date.day}"
    return {"id": item.id, "date": item.date.isoformat(), "when": when,
            "workout": payload(workout, ftp) if workout else None,
            "from_recommendation": item.recommendation_id is not None}


class WorkoutView(APIView):
    """One workout from the library, with watts for a given FTP (to preview a different FTP)."""

    def get(self, request, key):
        workout = WORKOUTS.get(key)
        if workout is None:
            return Response({"detail": "No workout with that name."}, status=status.HTTP_404_NOT_FOUND)
        try:
            ftp = int(request.query_params["ftp"]) if "ftp" in request.query_params else None
        except ValueError:
            return Response({"ftp": ["Give FTP as whole watts."]}, status=status.HTTP_400_BAD_REQUEST)
        if ftp is None:
            current, _ = planning.ftp_on(list(FtpRecord.objects.filter(owner=request.user)), _today(request.user))
            ftp = current.watts if current else None
        if ftp is not None and not 50 <= ftp <= 600:
            return Response({"ftp": ["FTP must be between 50 and 600 W."]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload(workout, ftp))


class NextWorkoutView(APIView):
    def get(self, request):
        user = request.user
        today = _today(user)
        settings = settings_for(user)
        records = list(FtpRecord.objects.filter(owner=user))
        current, _ = planning.ftp_on(records, today)
        ftp = current.watts if records else None
        scheduled = [_planned_payload(p, ftp, today) for p in PlannedWorkout.objects.filter(owner=user, date__gte=today)]
        base = {"engine_version": next_workout.ENGINE_VERSION, "today": today.isoformat(),
                "ftp": planning.ftp_payload(current) if records else None, "scheduled": scheduled}
        if not records:
            return Response({**base, "status": "needs_ftp", "recommendation": None,
                             "message": "Set your FTP so Baseline can suggest workouts with the right power targets."})

        decision = next_workout.recommend(planning.ride_facts(user, settings, today), today)
        digest = planning.inputs_digest(decision, today)
        try:
            with transaction.atomic():
                log, _ = Recommendation.objects.get_or_create(
                    owner=user, inputs_digest=digest,
                    defaults={
                        "for_date": today, "engine_version": next_workout.ENGINE_VERSION, "rule_id": decision.rule_id,
                        "workout_key": decision.workout_key, "alternatives": [k for k, _ in decision.alternatives],
                        "evidence": next_workout.evidence_payload(decision.evidence),
                    },
                )
        except IntegrityError:
            log = Recommendation.objects.get(owner=user, inputs_digest=digest)

        def option(key, why):
            if key == "rest":
                return {**next_workout.REST, "why": why}
            return {**payload(WORKOUTS[key], ftp), "why": why}

        return Response({**base, "status": "ready", "recommendation": {
            "id": log.id,
            "rule": {"id": decision.rule_id, "name": decision.rule_name, "version": next_workout.ENGINE_VERSION},
            "workout": payload(WORKOUTS[decision.workout_key], ftp),
            "headline": decision.headline,
            "reasons": decision.reasons,
            "evidence": next_workout.evidence_payload(decision.evidence),
            "limits": decision.limits,
            "support": decision.support,
            "alternatives": [option(key, why) for key, why in decision.alternatives],
            "response": log.response or None,
        }})


class RecommendationResponseSerializer(serializers.Serializer):
    response = serializers.ChoiceField(choices=["dismissed"])


class RecommendationResponseView(APIView):
    def post(self, request, pk):
        log = get_object_or_404(Recommendation, pk=pk, owner=request.user)
        serializer = RecommendationResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        log.response = serializer.validated_data["response"]
        log.responded_at = timezone.now()
        log.save(update_fields=["response", "responded_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class PlanSerializer(serializers.Serializer):
    workout_key = serializers.ChoiceField(choices=sorted(WORKOUTS))
    date = serializers.DateField()
    recommendation_id = serializers.IntegerField(required=False, allow_null=True)


class ScheduleView(APIView):
    def get(self, request):
        today = _today(request.user)
        current, _ = planning.ftp_on(list(FtpRecord.objects.filter(owner=request.user)), today)
        items = PlannedWorkout.objects.filter(owner=request.user, date__gte=today)
        return Response([_planned_payload(p, current.watts if current else None, today) for p in items])

    def post(self, request):
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        today = _today(request.user)
        if data["date"] < today:
            return Response({"date": ["Choose today or a later date."]}, status=status.HTTP_400_BAD_REQUEST)
        log = None
        if data.get("recommendation_id"):
            log = get_object_or_404(Recommendation, pk=data["recommendation_id"], owner=request.user)
            log.response = Recommendation.Response.ACCEPTED
            log.chosen_workout_key = data["workout_key"]
            log.responded_at = timezone.now()
            log.save(update_fields=["response", "chosen_workout_key", "responded_at"])
        item = PlannedWorkout.objects.create(owner=request.user, date=data["date"], workout_key=data["workout_key"], recommendation=log)
        current, _ = planning.ftp_on(list(FtpRecord.objects.filter(owner=request.user)), today)
        return Response(_planned_payload(item, current.watts if current else None, today), status=status.HTTP_201_CREATED)


class ScheduleDetailView(APIView):
    def delete(self, request, pk):
        get_object_or_404(PlannedWorkout, pk=pk, owner=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
