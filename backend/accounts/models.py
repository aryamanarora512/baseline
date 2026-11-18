from zoneinfo import available_timezones

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .sports import visible_views


# Who Baseline is for. Under 13s need a parent's consent to have an account, which Baseline
# doesn't collect, so they can't sign up.
MIN_AGE, MAX_AGE = 13, 100


def normalize_email(email: str) -> str:
    """Emails are matched case-insensitively, so store them lowercased."""
    return email.strip().lower()


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Account identity only. Everything the athlete edits lives on Profile."""

    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


def validate_time_zone(value: str) -> None:
    if value not in available_timezones():
        raise ValidationError(f"“{value}” is not a recognised time zone.")


class Profile(models.Model):
    class DistanceUnit(models.TextChoices):
        KILOMETRES = "km", "Kilometres"
        MILES = "mi", "Miles"

    class WeightUnit(models.TextChoices):
        KILOGRAMS = "kg", "Kilograms"
        POUNDS = "lb", "Pounds"

    class SwimUnit(models.TextChoices):
        YARDS = "yd", "Yards"
        METRES = "m", "Metres"

    class WeekStart(models.TextChoices):
        MONDAY = "monday", "Monday"
        SUNDAY = "sunday", "Sunday"

    class Sport(models.TextChoices):
        CYCLING = "cycling", "Cycling"
        RUNNING = "running", "Running"
        STRENGTH = "strength", "Strength"
        TRIATHLON = "triathlon", "Triathlon"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=60, blank=True)
    # IANA name used to display dates; stored instants are always UTC.
    time_zone = models.CharField(max_length=64, default="UTC", validators=[validate_time_zone])
    distance_unit = models.CharField(max_length=2, choices=DistanceUnit.choices, default=DistanceUnit.KILOMETRES)
    weight_unit = models.CharField(max_length=2, choices=WeightUnit.choices, default=WeightUnit.KILOGRAMS)
    swim_unit = models.CharField(max_length=2, choices=SwimUnit.choices, default=SwimUnit.YARDS)
    # Weekly totals group activities into weeks that begin on this day, in time_zone.
    week_start = models.CharField(max_length=6, choices=WeekStart.choices, default=WeekStart.MONDAY)
    goal = models.CharField(max_length=140, blank=True)
    # Heart rate the athlete can hold for about an hour; anchors heart-rate zones.
    threshold_hr = models.PositiveSmallIntegerField(null=True, blank=True)
    # Highest heart rate the athlete knows they reach. Shown as "% of max" beside the zones.
    max_hr = models.PositiveSmallIntegerField(null=True, blank=True)
    # The year they were born, from the age they gave in onboarding. Only the year is kept.
    # Nothing reads it to set training yet; it's there so age can count once reviewed
    # evidence says how (decision 060).
    birth_year = models.PositiveSmallIntegerField(null=True, blank=True)

    primary_sport = models.CharField(max_length=16, choices=Sport.choices, blank=True)
    additional_sports = models.JSONField(default=list, blank=True)
    powerlifting_emphasis = models.BooleanField(default=False)
    setup_complete = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile for {self.user}"

    @property
    def views(self) -> list[str]:
        return visible_views(self.primary_sport, self.additional_sports)

    @classmethod
    def for_user(cls, user) -> "Profile":
        profile, _ = cls.objects.get_or_create(user=user)
        return profile
