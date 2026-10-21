"""Recorded training: activities and where they came from.

Conventions (see docs/METRICS.md):
- All instants are timezone-aware UTC. Weeks are formed later in the athlete's time zone.
- Measurements are stored in SI units (metres, seconds). Conversion happens only for display.
- A missing measurement is NULL, never 0. A recorded zero is a real value.
- The three durations mean different things and are never substituted for each other.
"""

import uuid

from django.conf import settings
from django.db import models


class ImportedFile(models.Model):
    """Provenance for one uploaded file. The file itself is not kept."""

    class Format(models.TextChoices):
        FIT = "fit", "FIT"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="imported_files")
    file_name = models.CharField(max_length=255)
    file_format = models.CharField(max_length=8, choices=Format.choices)
    # SHA-256 of the exact bytes: importing the same file twice is detected per athlete.
    content_hash = models.CharField(max_length=64)
    size_bytes = models.PositiveIntegerField()
    device = models.CharField(max_length=120, blank=True)
    file_created_at = models.DateTimeField(null=True, blank=True)
    parser_version = models.CharField(max_length=16)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "content_hash"], name="unique_file_per_owner"),
        ]

    def __str__(self):
        return f"{self.file_name} ({self.owner})"


class Activity(models.Model):
    class Sport(models.TextChoices):
        CYCLING = "cycling", "Cycling"
        RUNNING = "running", "Running"
        SWIMMING = "swimming", "Swimming"
        # The gap between legs of a multisport file. Never counted as training.
        TRANSITION = "transition", "Transition"

    class Environment(models.TextChoices):
        UNKNOWN = "", "Unknown"
        INDOOR = "indoor", "Indoor"
        OUTDOOR = "outdoor", "Outdoor"
        POOL = "pool", "Pool"
        OPEN_WATER = "open_water", "Open water"

    class Source(models.TextChoices):
        MANUAL = "manual", "Logged manually"
        FIT = "fit", "FIT file"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="activities")
    sport = models.CharField(max_length=16, choices=Sport.choices)
    name = models.CharField(max_length=120)
    started_at = models.DateTimeField()

    # Start to finish, including pauses and stops.
    elapsed_seconds = models.FloatField(null=True, blank=True)
    # Time the recording timer ran: excludes auto-pause. In pool swims the timer
    # keeps running during rest, so this includes rest intervals.
    timer_seconds = models.FloatField(null=True, blank=True)
    distance_m = models.FloatField(null=True, blank=True)
    elevation_gain_m = models.FloatField(null=True, blank=True)
    environment = models.CharField(max_length=16, choices=Environment.choices, blank=True, default="")
    # Distance in a virtual world (e.g. a trainer app), not on the road.
    is_virtual = models.BooleanField(default=False)

    # Swimming. Pool settings as configured on the device or entered by the athlete.
    pool_length_m = models.FloatField(null=True, blank=True)
    pool_length_unit = models.CharField(max_length=2, blank=True, default="")  # "m", "yd", or unknown
    # Time spent swimming eligible lengths: excludes rest and lengths marked as drills.
    active_swim_seconds = models.FloatField(null=True, blank=True)
    # Distance covered during active_swim_seconds; the denominator for active pace.
    pace_distance_m = models.FloatField(null=True, blank=True)

    # Short machine-readable notes about what is missing or excluded, e.g. "no_length_data".
    quality_flags = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, max_length=2000)

    source = models.CharField(max_length=8, choices=Source.choices)
    source_file = models.ForeignKey(ImportedFile, on_delete=models.CASCADE, null=True, blank=True, related_name="activities")
    # Legs of one multisport file share a group. There is no separate parent activity,
    # so each leg is counted exactly once.
    multisport_group = models.UUIDField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["owner", "sport", "started_at"])]

    def __str__(self):
        return f"{self.name} ({self.started_at:%Y-%m-%d})"

    @staticmethod
    def new_group() -> uuid.UUID:
        return uuid.uuid4()
