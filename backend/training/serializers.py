from rest_framework import serializers

from . import strength, units
from .exercises import EXERCISES
from .models import Activity, StrengthSet
from .progress import Settings, local_date, pool_context

QUALITY_NOTES = {
    "no_length_data": "No per-length timing in this swim, so active pace isn't available.",
    "lengths_excluded_from_pace": "Some lengths (drills, or lengths without timing) count toward distance but not pace.",
    "elapsed_time_only": "Only elapsed time was recorded. It isn't used as moving time.",
}
SPORT_NOUNS = {"cycling": "ride", "running": "run", "swimming": "swim", "strength": "lift", "transition": "transition"}
ENVIRONMENTS_BY_SPORT = {
    "cycling": {"", "indoor", "outdoor"},
    "running": {"", "indoor", "outdoor"},
    "swimming": {"", "pool", "open_water"},
}


def activity_display(activity: Activity, settings: Settings) -> dict:
    """Every value formatted in the athlete's units; None where nothing was recorded."""
    long_unit = settings.swim_unit if activity.sport == "swimming" else settings.distance_unit
    pace = None
    if activity.active_swim_seconds and activity.pace_distance_m and pool_context(activity):
        per_100 = activity.active_swim_seconds / units.from_metres(activity.pace_distance_m, settings.swim_unit) * 100
        pace = units.format_pace(per_100, settings.swim_unit)
    context = pool_context(activity)
    return {
        "distance": units.format_distance(activity.distance_m, long_unit) if activity.distance_m is not None else None,
        "timer": units.format_duration(activity.timer_seconds) if activity.timer_seconds is not None else None,
        "elapsed": units.format_duration(activity.elapsed_seconds) if activity.elapsed_seconds is not None else None,
        "elevation": (f"{round(units.from_metres(activity.elevation_gain_m, units.elevation_unit(settings.distance_unit))):,} "
                      f"{units.elevation_unit(settings.distance_unit)}") if activity.elevation_gain_m is not None else None,
        "active_swim": units.format_duration(activity.active_swim_seconds) if activity.active_swim_seconds else None,
        "pace_distance": units.format_distance(activity.pace_distance_m, settings.swim_unit) if activity.pace_distance_m else None,
        "pace": pace,
        "pool": context[1] if context else None,
        "environment": Activity.Environment(activity.environment).label if activity.environment else "Unknown",
    }


def strength_detail(activity: Activity, weight_unit: str) -> dict | None:
    """A weightlifting session's sets, grouped by exercise in the order they were done."""
    if activity.sport != Activity.Sport.STRENGTH:
        return None
    groups: list[dict] = []
    for logged in activity.sets.all():  # ordered by position; prefetched by list views
        exercise = EXERCISES.get(logged.exercise)
        if not groups or groups[-1]["key"] != logged.exercise:
            groups.append({"key": logged.exercise, "name": exercise.name if exercise else logged.exercise, "sets": []})
        label = (strength.set_label(strength.LoggedSet(logged.weight_kg, logged.reps), exercise, weight_unit)
                 if exercise else f"{strength.format_weight(logged.weight_kg, weight_unit)} × {logged.reps}")
        groups[-1]["sets"].append({"weight_kg": logged.weight_kg, "reps": logged.reps, "display": label})
    count = sum(len(g["sets"]) for g in groups)
    exercises = len({g["key"] for g in groups})
    return {
        "exercises": groups,
        "set_count": count,
        "summary": f"{exercises} exercise{'s' if exercises != 1 else ''} · {count} set{'s' if count != 1 else ''}",
        "weight_unit": weight_unit,
    }


class ActivitySerializer(serializers.ModelSerializer):
    local_date = serializers.SerializerMethodField()
    display = serializers.SerializerMethodField()
    quality_notes = serializers.SerializerMethodField()
    source_detail = serializers.SerializerMethodField()
    has_samples = serializers.SerializerMethodField()
    strength = serializers.SerializerMethodField()

    class Meta:
        model = Activity
        fields = [
            "id", "sport", "name", "started_at", "local_date",
            "elapsed_seconds", "timer_seconds", "distance_m", "elevation_gain_m",
            "environment", "is_virtual", "pool_length_m", "pool_length_unit",
            "active_swim_seconds", "pace_distance_m", "quality_flags", "quality_notes",
            "notes", "source", "source_detail", "multisport_group", "display", "has_samples", "strength",
        ]
        read_only_fields = fields

    def _settings(self) -> Settings:
        return self.context["settings"]

    def get_local_date(self, obj):
        return local_date(obj, self._settings()).isoformat()

    def get_display(self, obj):
        return activity_display(obj, self._settings())

    def get_quality_notes(self, obj):
        return [QUALITY_NOTES[f] for f in obj.quality_flags if f in QUALITY_NOTES]

    def get_has_samples(self, obj):
        return obj.analysis_summary is not None

    def get_strength(self, obj):
        return strength_detail(obj, self._settings().weight_unit)

    def get_source_detail(self, obj):
        if obj.source_file is None:
            return {"label": "Logged manually"}
        f = obj.source_file
        return {"label": "Imported FIT file", "file_name": f.file_name, "device": f.device,
                "imported_at": f.imported_at, "parser_version": f.parser_version}


class ActivityMetadataSerializer(serializers.ModelSerializer):
    """What can be corrected on any activity, including imported ones."""

    class Meta:
        model = Activity
        fields = ["name", "notes", "environment"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the activity a name.")
        return value

    def validate(self, attrs):
        environment = attrs.get("environment")
        if environment is not None and environment not in ENVIRONMENTS_BY_SPORT.get(self.instance.sport, {""}):
            raise serializers.ValidationError({"environment": "That setting doesn't apply to this sport."})
        return attrs


class ManualActivitySerializer(serializers.Serializer):
    """A ride, run, or swim entered by hand. Values arrive in the athlete's units
    and are stored in metres and seconds."""

    sport = serializers.ChoiceField(choices=["cycling", "running", "swimming"])
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    started_at = serializers.DateTimeField()
    distance = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=1_000_000)
    distance_unit = serializers.ChoiceField(choices=["km", "mi", "m", "yd"], required=False)
    timer_seconds = serializers.FloatField(required=False, allow_null=True, min_value=1, max_value=48 * 3600)
    elapsed_seconds = serializers.FloatField(required=False, allow_null=True, min_value=1, max_value=48 * 3600)
    elevation_gain = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=30_000)
    elevation_unit = serializers.ChoiceField(choices=["m", "ft"], required=False)
    environment = serializers.ChoiceField(choices=["", "indoor", "outdoor", "pool", "open_water"], required=False, default="")
    pool_length = serializers.FloatField(required=False, allow_null=True, min_value=10, max_value=100)
    pool_length_unit = serializers.ChoiceField(choices=["m", "yd"], required=False)
    active_swim_seconds = serializers.FloatField(required=False, allow_null=True, min_value=1, max_value=24 * 3600)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    def validate(self, attrs):
        sport = attrs["sport"]
        errors = {}
        if attrs.get("environment", "") not in ENVIRONMENTS_BY_SPORT[sport]:
            errors["environment"] = "That setting doesn't apply to this sport."
        if attrs.get("distance") is not None and not attrs.get("distance_unit"):
            errors["distance_unit"] = "Choose a unit for the distance."
        if attrs.get("elevation_gain") is not None and not attrs.get("elevation_unit"):
            errors["elevation_unit"] = "Choose a unit for the elevation."
        if sport == "swimming":
            if attrs.get("distance") in (None, 0):
                errors["distance"] = "Enter how far you swam."
            if attrs.get("pool_length") is not None and not attrs.get("pool_length_unit"):
                errors["pool_length_unit"] = "Choose metres or yards for the pool."
            active, timer = attrs.get("active_swim_seconds"), attrs.get("timer_seconds")
            if active and timer and active > timer:
                errors["active_swim_seconds"] = "Swimming time can't be longer than the whole session."
        elif attrs.get("distance") is None and attrs.get("timer_seconds") is None:
            errors["distance"] = "Enter a distance, a moving time, or both."
        timer, elapsed = attrs.get("timer_seconds"), attrs.get("elapsed_seconds")
        if timer and elapsed and timer > elapsed:
            errors["timer_seconds"] = "Moving time can't be longer than elapsed time."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def to_model_fields(self) -> dict:
        d = self.validated_data
        distance_m = units.to_metres(d["distance"], d["distance_unit"]) if d.get("distance") is not None else None
        fields = {
            "sport": d["sport"],
            "started_at": d["started_at"],
            "distance_m": distance_m,
            "timer_seconds": d.get("timer_seconds"),
            "elapsed_seconds": d.get("elapsed_seconds"),
            "elevation_gain_m": units.to_metres(d["elevation_gain"], d["elevation_unit"]) if d.get("elevation_gain") is not None else None,
            "environment": d.get("environment", ""),
            "notes": d.get("notes", ""),
            "pool_length_m": None, "pool_length_unit": "", "active_swim_seconds": None, "pace_distance_m": None,
            "quality_flags": [],
        }
        if d["sport"] == "swimming":
            if d.get("pool_length") is not None:
                fields["pool_length_m"] = units.to_metres(d["pool_length"], d["pool_length_unit"])
                fields["pool_length_unit"] = d["pool_length_unit"]
            if d.get("active_swim_seconds"):
                # For a manual swim, the swimming time covers the whole distance entered.
                fields["active_swim_seconds"] = d["active_swim_seconds"]
                fields["pace_distance_m"] = distance_m
            else:
                fields["quality_flags"] = ["no_length_data"]
        if name := (d.get("name") or "").strip():
            fields["name"] = name
        return fields


class StrengthSetInput(serializers.Serializer):
    exercise = serializers.ChoiceField(choices=list(EXERCISES), error_messages={"invalid_choice": "That exercise isn't in the catalog."})
    weight = serializers.FloatField(min_value=0, max_value=2000)
    reps = serializers.IntegerField(min_value=1, max_value=100)


class StrengthSessionSerializer(serializers.Serializer):
    """A weightlifting session typed in by the athlete. Weights arrive in the
    athlete's unit and are stored in kilograms."""

    MAX_KG = 600  # above any recorded lift; catches unit mix-ups

    started_at = serializers.DateTimeField()
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    weight_unit = serializers.ChoiceField(choices=["kg", "lb"])
    sets = serializers.ListField(child=StrengthSetInput(), min_length=1, max_length=StrengthSet.MAX_PER_SESSION,
                                 error_messages={"min_length": "Add at least one set.",
                                                 "max_length": f"A session can have at most {StrengthSet.MAX_PER_SESSION} sets."})

    def validate(self, attrs):
        problems = []
        for number, entry in enumerate(attrs["sets"], start=1):
            exercise = EXERCISES[entry["exercise"]]
            kg = strength.to_kg(entry["weight"], attrs["weight_unit"])
            if not exercise.bodyweight and kg <= 0:
                problems.append(f"Set {number} ({exercise.name}) needs a weight above 0.")
            elif kg > self.MAX_KG:
                problems.append(f"Set {number} ({exercise.name}) is heavier than any recorded lift. Check the unit.")
        if problems:
            raise serializers.ValidationError({"sets": problems})
        return attrs

    def save_to(self, activity: Activity) -> Activity:
        """Fill `activity` (new or existing) from the validated data and replace its sets."""
        d = self.validated_data
        activity.started_at = d["started_at"]
        activity.notes = d.get("notes", "")
        if name := (d.get("name") or "").strip():
            activity.name = name
        activity.save()
        activity.sets.all().delete()
        StrengthSet.objects.bulk_create([
            StrengthSet(activity=activity, position=position, exercise=entry["exercise"],
                        weight_kg=strength.to_kg(entry["weight"], d["weight_unit"]), reps=entry["reps"])
            for position, entry in enumerate(d["sets"])
        ])
        return activity
