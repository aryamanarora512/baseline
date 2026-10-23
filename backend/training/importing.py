"""Saving a parsed FIT file: one transaction, every session or none."""

import hashlib

from django.db import transaction

from . import ride_analysis
from .fit_import import PARSER_VERSION, ParsedFile
from .models import Activity, ActivityStream, ImportedFile
from .serializers import SPORT_NOUNS


def default_name(sport: str, started_at, settings) -> str:
    hour = started_at.astimezone(settings.time_zone).hour
    part = "Morning" if 5 <= hour < 12 else "Afternoon" if 12 <= hour < 17 else "Evening" if 17 <= hour < 22 else "Night"
    return f"{part} {SPORT_NOUNS[sport]}"


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def save_import(user, file_name: str, data: bytes, parsed: ParsedFile, settings, *, name_prefix: str = "", notes: str = "") -> list[Activity]:
    """Raises IntegrityError if this athlete already imported the same bytes."""
    group = Activity.new_group() if len(parsed.sessions) > 1 else None
    with transaction.atomic():
        record = ImportedFile.objects.create(
            owner=user, file_name=file_name[:255], file_format=ImportedFile.Format.FIT,
            content_hash=content_hash(data), size_bytes=len(data), device=parsed.device,
            file_created_at=parsed.file_created_at, parser_version=PARSER_VERSION,
        )
        activities = []
        for s in parsed.sessions:
            has_samples = bool(s.offsets) and any(c is not None for c in (s.power, s.heart_rate, s.cadence))
            activity = Activity.objects.create(
                owner=user, source=Activity.Source.FIT, source_file=record, multisport_group=group,
                name=f"{name_prefix}{default_name(s.sport, s.started_at, settings)}", notes=notes,
                sport=s.sport, started_at=s.started_at,
                elapsed_seconds=s.elapsed_seconds, timer_seconds=s.timer_seconds, distance_m=s.distance_m,
                elevation_gain_m=s.elevation_gain_m, environment=s.environment, is_virtual=s.is_virtual,
                pool_length_m=s.pool_length_m, pool_length_unit=s.pool_length_unit,
                active_swim_seconds=s.active_swim_seconds, pace_distance_m=s.pace_distance_m,
                quality_flags=s.quality_flags,
                analysis_summary=ride_analysis.summarise(s.offsets, s.power, s.heart_rate, s.cadence) if has_samples else None,
            )
            if has_samples:
                ActivityStream.objects.create(activity=activity, offsets=s.offsets, power=s.power,
                                              heart_rate=s.heart_rate, cadence=s.cadence)
            activities.append(activity)
        return activities
