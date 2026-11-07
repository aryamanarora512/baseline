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
        # A gym session; its sets are StrengthSet rows. Distance and durations stay empty.
        STRENGTH = "strength", "Weightlifting"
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
    # FTP-independent ride summary (power, heart rate, cadence, histograms) computed at
    # import by ride_analysis.summarise; None when no samples were recorded.
    analysis_summary = models.JSONField(null=True, blank=True)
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


class ActivityStream(models.Model):
    """Recorded samples for one activity, stored as arrays in a single row rather
    than one database row per sample (a 2-hour ride is about 7,000 samples)."""

    MAX_SAMPLES = 86_400  # 24 hours at 1 Hz

    activity = models.OneToOneField(Activity, on_delete=models.CASCADE, related_name="stream")
    # Seconds since the activity started, one per sample; spacing can be irregular.
    offsets = models.JSONField()
    # One value per sample, None where the sensor recorded nothing. The whole
    # channel is None when the file had no such sensor.
    power = models.JSONField(null=True, blank=True)
    heart_rate = models.JSONField(null=True, blank=True)
    cadence = models.JSONField(null=True, blank=True)

    def __str__(self):
        return f"Samples for {self.activity}"


class StrengthSet(models.Model):
    """One set in a weightlifting session: an exercise, a weight, and repetitions."""

    MAX_PER_SESSION = 100

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name="sets")
    position = models.PositiveSmallIntegerField()  # order within the session, from 0
    exercise = models.CharField(max_length=40)  # a key in training/exercises.py
    # Kilograms. For a dumbbell exercise, one dumbbell; for a bodyweight exercise,
    # the load added to the body, where 0 means body weight alone.
    weight_kg = models.FloatField()
    reps = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["activity", "position"]
        constraints = [models.UniqueConstraint(fields=["activity", "position"], name="one_set_per_position")]
        indexes = [models.Index(fields=["exercise"])]

    def __str__(self):
        return f"{self.exercise}: {self.weight_kg:g} kg × {self.reps}"


class FtpRecord(models.Model):
    """A dated functional threshold power the athlete entered. Never inferred."""

    class Source(models.TextChoices):
        ENTERED = "entered", "Entered by you"
        TEST = "test", "From a test you did"
        # Baseline's estimate from rides, saved only when the athlete chose to use it.
        ESTIMATE = "estimate", "Estimated from your rides"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ftp_records")
    watts = models.PositiveSmallIntegerField()
    effective_date = models.DateField()
    source = models.CharField(max_length=8, choices=Source.choices, default=Source.ENTERED)
    note = models.CharField(max_length=140, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_date", "-created_at"]

    def __str__(self):
        return f"{self.watts} W from {self.effective_date}"


class Recommendation(models.Model):
    """Every suggestion the planning engine made, what it was based on, and how
    the athlete responded. This log is the training data for any future model."""

    class Response(models.TextChoices):
        NONE = "", "No response"
        ACCEPTED = "accepted", "Added to schedule"
        DISMISSED = "dismissed", "Dismissed"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recommendations")
    created_at = models.DateTimeField(auto_now_add=True)
    for_date = models.DateField()
    engine_version = models.CharField(max_length=16)
    rule_id = models.CharField(max_length=40)
    workout_key = models.CharField(max_length=40)
    alternatives = models.JSONField(default=list)
    # The facts the rule used: recent sessions with their categories and intensities.
    evidence = models.JSONField(default=list)
    inputs_digest = models.CharField(max_length=64)
    response = models.CharField(max_length=10, choices=Response.choices, blank=True, default="")
    chosen_workout_key = models.CharField(max_length=40, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["owner", "inputs_digest"], name="one_recommendation_per_state")]


class PlannedWorkout(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="planned_workouts")
    date = models.DateField()
    workout_key = models.CharField(max_length=40)
    recommendation = models.ForeignKey(Recommendation, on_delete=models.SET_NULL, null=True, blank=True, related_name="planned")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date", "created_at"]


class WeeklySession(models.Model):
    """One session in the athlete's usual week: a template that repeats every week.
    The next session on the main page is read from it."""

    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    class Focus(models.TextChoices):
        EASY = "easy", "Easy"
        ENDURANCE = "endurance", "Endurance"
        LONG = "long", "Long"
        TEMPO = "tempo", "Tempo"
        INTERVALS = "intervals", "Intervals"
        TECHNIQUE = "technique", "Technique"
        STRENGTH = "strength", "Strength"

    class TimeOfDay(models.TextChoices):
        ANY = "", "Any time"
        MORNING = "morning", "Morning"
        MIDDAY = "midday", "Midday"
        EVENING = "evening", "Evening"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="weekly_sessions")
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    position = models.PositiveSmallIntegerField(default=0)  # order within the day
    sport = models.CharField(max_length=16)  # cycling, running, swimming, or strength
    focus = models.CharField(max_length=16, choices=Focus.choices)
    minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    time_of_day = models.CharField(max_length=8, choices=TimeOfDay.choices, blank=True, default="")

    class Meta:
        ordering = ["weekday", "position"]


class TrainingSetup(models.Model):
    """What the athlete told Baseline about their training life. Changing it never
    touches recorded activities; a plan keeps a copy of what it was built from."""

    class Experience(models.TextChoices):
        NEW = "new", "Just starting"
        SOME = "some", "Train regularly"
        EXPERIENCED = "experienced", "Years of structured training"

    class Equipment(models.TextChoices):
        FULL_GYM = "full_gym", "Full gym"
        DUMBBELLS = "dumbbells", "Dumbbells"
        BODYWEIGHT = "bodyweight", "Body weight"

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="training_setup")
    experience = models.CharField(max_length=12, choices=Experience.choices)
    # NULL means "not sure": the planner then reads recorded training or assumes, and says so.
    recent_sessions_per_week = models.PositiveSmallIntegerField(null=True, blank=True)
    weekly_minutes = models.PositiveSmallIntegerField()
    longest_session_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    equipment = models.CharField(max_length=12, choices=Equipment.choices, default=Equipment.FULL_GYM)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class TrainingGoal(models.Model):
    """What the athlete wants from one sport. Replaced goals stay, inactive, as history."""

    class Role(models.TextChoices):
        PRIMARY = "primary", "Primary goal"
        SECONDARY = "secondary", "Secondary goal"
        MAINTAIN = "maintain", "Maintain"

    class Kind(models.TextChoices):
        NONE = "", "None"
        FURTHER = "further", "Go further"
        FASTER = "faster", "Get faster"
        STRONGER = "stronger", "Get stronger"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="training_goals")
    sport = models.CharField(max_length=16)  # a key in plan_templates.PLANNABLE_SPORTS
    role = models.CharField(max_length=10, choices=Role.choices)
    kind = models.CharField(max_length=10, choices=Kind.choices, blank=True, default="")
    target_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-active", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "sport"], condition=models.Q(active=True), name="one_active_goal_per_sport"),
            models.UniqueConstraint(fields=["owner"], condition=models.Q(active=True, role="primary"), name="one_primary_goal"),
        ]


class ScheduleAvailability(models.Model):
    """A weekday the athlete can usually train, and when."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="availability")
    weekday = models.PositiveSmallIntegerField(choices=WeeklySession.Weekday.choices)
    time_of_day = models.CharField(max_length=8, choices=WeeklySession.TimeOfDay.choices, blank=True, default="")

    class Meta:
        ordering = ["weekday"]
        constraints = [models.UniqueConstraint(fields=["owner", "weekday"], name="one_availability_per_weekday")]


class TrainingPlan(models.Model):
    """A saved block of training. Building a new one replaces the old one but keeps it."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        REPLACED = "replaced", "Replaced"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="training_plans")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField()
    end_date = models.DateField()
    planner_version = models.CharField(max_length=16)
    templates_version = models.CharField(max_length=16)
    weekly_minutes = models.PositiveSmallIntegerField()  # the budget it was built against
    # Exactly what the planner was given, and what it had to assume or leave out.
    inputs = models.JSONField()
    assumptions = models.JSONField(default=list)
    notes = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    replaced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["owner"], condition=models.Q(status="active"), name="one_active_plan")]


class PlannedSession(models.Model):
    """One dated session of a plan. Its structure is a copy, so later changes to the
    template library can't rewrite a plan the athlete already saw."""

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        COMPLETED = "completed", "Completed"
        SKIPPED = "skipped", "Skipped"

    plan = models.ForeignKey(TrainingPlan, on_delete=models.CASCADE, related_name="sessions")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="plan_sessions")
    date = models.DateField()
    time_of_day = models.CharField(max_length=8, choices=WeeklySession.TimeOfDay.choices, blank=True, default="")
    sport = models.CharField(max_length=16)
    template_key = models.CharField(max_length=40)
    title = models.CharField(max_length=60)
    focus = models.CharField(max_length=16, choices=WeeklySession.Focus.choices)
    intensity = models.CharField(max_length=8)  # easy, moderate, or hard
    minutes = models.PositiveSmallIntegerField()
    week_index = models.PositiveSmallIntegerField()  # 0 for the plan's first week
    recovery_week = models.BooleanField(default=False)
    structure = models.JSONField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLANNED)
    status_changed_at = models.DateTimeField(null=True, blank=True)
    # Set by an approved change, e.g. "Moved from Friday" or "Was 50 min". Empty if untouched.
    change_note = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["date", "id"]
        indexes = [models.Index(fields=["owner", "date"])]


class ScheduleConstraint(models.Model):
    """A one-off limit on one date, saved when the athlete approves a change: no
    training that day, or at most so many minutes. Later changes respect it."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="schedule_constraints")
    date = models.DateField()
    max_minutes = models.PositiveSmallIntegerField(null=True, blank=True)  # NULL means no training that day
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["date"]
        constraints = [models.UniqueConstraint(fields=["owner", "date"], name="one_constraint_per_date")]
