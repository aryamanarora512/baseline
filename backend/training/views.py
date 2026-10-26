"""Activities, FIT import, and progress endpoints.

Every query starts from the signed-in athlete's own rows, so another athlete's
activity, file, or week of evidence is simply not found (404).
"""

import logging
from datetime import date, datetime, timedelta

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Profile

from . import progress
from .fit_import import MAX_FIT_BYTES, FitImportError, ParsedSession, parse_fit
from .importing import content_hash, default_name, save_import
from .models import Activity, ImportedFile
from .serializers import (
    QUALITY_NOTES,
    ActivityMetadataSerializer,
    ActivitySerializer,
    ManualActivitySerializer,
    activity_display,
)

logger = logging.getLogger(__name__)
DUPLICATE_WINDOW = timedelta(minutes=10)


def settings_for(user) -> progress.Settings:
    return progress.Settings.from_profile(Profile.for_user(user))


def possible_duplicates(user, sport: str, started_at: datetime, settings, exclude_file=None) -> list[dict]:
    """Other recordings that may be the same session. Shown for review, never merged automatically."""
    nearby = Activity.objects.filter(
        owner=user, sport=sport,
        started_at__gte=started_at - DUPLICATE_WINDOW, started_at__lte=started_at + DUPLICATE_WINDOW,
    )
    if exclude_file is not None:
        nearby = nearby.exclude(source_file=exclude_file)
    return [{"id": a.id, "name": a.name, "local_date": progress.local_date(a, settings).isoformat(),
             "source": a.get_source_display()} for a in nearby]


class ActivityListView(APIView):
    def get(self, request):
        settings = settings_for(request.user)
        activities = Activity.objects.filter(owner=request.user).select_related("source_file").prefetch_related("sets")
        if sport := request.query_params.get("sport"):
            activities = activities.filter(sport__in=progress.SPORT_ACTIVITIES.get(sport, [sport]))
        if request.query_params.get("analysis") == "1":
            activities = activities.filter(analysis_summary__isnull=False)
        return Response({
            "count": activities.count(),
            "results": ActivitySerializer(activities[:200], many=True, context={"settings": settings}).data,
        })

    def post(self, request):
        serializer = ManualActivitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        settings = settings_for(request.user)
        fields = serializer.to_model_fields()
        fields.setdefault("name", default_name(fields["sport"], fields["started_at"], settings))
        activity = Activity.objects.create(owner=request.user, source=Activity.Source.MANUAL, **fields)
        return Response(ActivitySerializer(activity, context={"settings": settings}).data, status=status.HTTP_201_CREATED)


class ActivityDetailView(APIView):
    def _get(self, request, pk) -> Activity:
        return get_object_or_404(Activity.objects.select_related("source_file").prefetch_related("sets"), pk=pk, owner=request.user)

    def get(self, request, pk):
        return Response(ActivitySerializer(self._get(request, pk), context={"settings": settings_for(request.user)}).data)

    def patch(self, request, pk):
        """Correct the name, notes, or setting of any activity."""
        activity = self._get(request, pk)
        serializer = ActivityMetadataSerializer(activity, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ActivitySerializer(activity, context={"settings": settings_for(request.user)}).data)

    def put(self, request, pk):
        """Replace every value of a manually logged activity. Imported measurements stay as recorded."""
        activity = self._get(request, pk)
        if activity.sport == Activity.Sport.STRENGTH:
            return Response({"detail": "Edit a weightlifting session's sets with PUT /api/strength/sessions/{id}/."},
                            status=status.HTTP_400_BAD_REQUEST)
        if activity.source != Activity.Source.MANUAL:
            return Response({"detail": "Measurements from an imported file can't be edited. You can change its name, notes, or setting."},
                            status=status.HTTP_400_BAD_REQUEST)
        serializer = ManualActivitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = serializer.to_model_fields()
        if fields["sport"] != activity.sport:
            return Response({"sport": ["An activity's sport can't be changed. Delete it and log it again."]},
                            status=status.HTTP_400_BAD_REQUEST)
        for key, value in fields.items():
            setattr(activity, key, value)
        activity.save()
        return Response(ActivitySerializer(activity, context={"settings": settings_for(request.user)}).data)

    def delete(self, request, pk):
        activity = self._get(request, pk)
        with transaction.atomic():
            source_file = activity.source_file
            activity.delete()
            # Forget the file once none of its activities remain, so it can be imported again.
            if source_file is not None and not source_file.activities.exists():
                source_file.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class FitUploadMixin:
    parser_classes = [MultiPartParser]
    throttle_scope = "imports"

    def read_upload(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            raise FitImportError("Choose a .fit file to import.")
        if upload.size > MAX_FIT_BYTES:
            raise FitImportError("This file is larger than 10 MB, which is more than an activity file should be.")
        if not upload.name.lower().endswith(".fit"):
            raise FitImportError("Only .fit activity files can be imported right now. If you have a .zip, unzip it first.")
        data = upload.read()
        return upload.name, data, content_hash(data)

    def session_preview(self, session: ParsedSession, user, settings) -> dict:
        unsaved = Activity(
            sport=session.sport, started_at=session.started_at, elapsed_seconds=session.elapsed_seconds,
            timer_seconds=session.timer_seconds, distance_m=session.distance_m,
            elevation_gain_m=session.elevation_gain_m, environment=session.environment,
            pool_length_m=session.pool_length_m, pool_length_unit=session.pool_length_unit,
            active_swim_seconds=session.active_swim_seconds, pace_distance_m=session.pace_distance_m,
        )
        return {
            "index": session.index,
            "sport": session.sport,
            "name": default_name(session.sport, session.started_at, settings),
            "started_at": session.started_at,
            "local_date": progress.local_date(unsaved, settings).isoformat(),
            "local_time": session.started_at.astimezone(settings.time_zone).strftime("%H:%M"),
            "display": activity_display(unsaved, settings),
            "quality_notes": [QUALITY_NOTES[f] for f in session.quality_flags if f in QUALITY_NOTES],
            "possible_duplicates": possible_duplicates(user, session.sport, session.started_at, settings),
        }


class FitPreviewView(FitUploadMixin, APIView):
    """Parse and validate a file without saving anything."""

    def post(self, request):
        try:
            file_name, data, digest = self.read_upload(request)
            parsed = parse_fit(data)
        except FitImportError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        settings = settings_for(request.user)
        existing = ImportedFile.objects.filter(owner=request.user, content_hash=digest).first()
        return Response({
            "file_name": file_name,
            "device": parsed.device,
            "sessions": [self.session_preview(s, request.user, settings) for s in parsed.sessions],
            "skipped": parsed.skipped,
            "multisport": len(parsed.sessions) > 1,
            "already_imported": {
                "imported_at": existing.imported_at,
                "activity_ids": list(existing.activities.values_list("id", flat=True)),
            } if existing else None,
        })


class FitImportView(FitUploadMixin, APIView):
    """Save every supported session in a file, all or nothing."""

    def post(self, request):
        try:
            file_name, data, digest = self.read_upload(request)
            parsed = parse_fit(data)
        except FitImportError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

        settings = settings_for(request.user)
        try:
            activities = save_import(request.user, file_name, data, parsed, settings)
        except IntegrityError:
            existing = ImportedFile.objects.get(owner=request.user, content_hash=digest)
            return Response({
                "detail": "You've already imported this file. Nothing was added.",
                "activity_ids": list(existing.activities.values_list("id", flat=True)),
            }, status=status.HTTP_409_CONFLICT)

        logger.info("fit imported user_id=%s sessions=%s bytes=%s", request.user.pk, len(activities), len(data))
        return Response({
            "activities": ActivitySerializer(activities, many=True, context={"settings": settings}).data,
            "skipped": parsed.skipped,
        }, status=status.HTTP_201_CREATED)


def _today(settings: progress.Settings) -> date:
    return timezone.now().astimezone(settings.time_zone).date()


def _progress_params(request):
    sport = request.query_params.get("sport", "")
    if sport not in progress.METRICS:
        return None, Response({"sport": [f"Choose one of: {', '.join(progress.METRICS)}."]}, status=400)
    metric = progress.metric_for(sport, request.query_params.get("metric") or progress.METRICS[sport][0].key)
    if metric is None:
        return None, Response({"metric": ["That metric isn't available for this sport."]}, status=400)
    include_indoor = request.query_params.get("include_indoor", "true").lower() != "false"
    return (sport, metric, include_indoor, request.query_params.get("context") or None), None


class ProgressView(APIView):
    def get(self, request):
        params, error = _progress_params(request)
        if error:
            return error
        sport, metric, include_indoor, context = params
        range_key = request.query_params.get("range", progress.DEFAULT_RANGE)
        if range_key not in progress.RANGES:
            return Response({"range": [f"Choose one of: {', '.join(progress.RANGES)}."]}, status=400)
        settings = settings_for(request.user)
        activities = list(Activity.objects.filter(owner=request.user))
        return Response(progress.build_progress(
            activities, sport, metric, range_key, _today(settings), settings,
            context=context, include_indoor=include_indoor,
        ))


class ProgressWeekView(APIView):
    def get(self, request):
        params, error = _progress_params(request)
        if error:
            return error
        sport, metric, include_indoor, context = params
        try:
            week = date.fromisoformat(request.query_params.get("week", ""))
        except ValueError:
            return Response({"week": ["Give the week's first day as YYYY-MM-DD."]}, status=400)
        settings = settings_for(request.user)
        if progress.week_of(week, settings.week_start) != week:
            return Response({"week": ["That date isn't the first day of a week in your settings."]}, status=400)
        activities = list(Activity.objects.filter(owner=request.user))
        return Response(progress.build_week_detail(
            activities, sport, metric, week, _today(settings), settings,
            context=context, include_indoor=include_indoor,
        ))
