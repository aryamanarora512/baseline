from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from .models import MAX_AGE, MIN_AGE, Profile, User, normalize_email
from .sports import SPORTS, normalize_additional_sports


class SignupSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    def validate_email(self, value):
        email = normalize_email(value)
        if User.objects.filter(email=email).exists():
            raise serializers.ValidationError("An account with this email already exists. Try logging in.")
        return email

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], user=User(email=attrs["email"]))
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": list(error.messages)})
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(max_length=64)
    token = serializers.CharField(max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class AccountDeleteSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class ProfileSerializer(serializers.ModelSerializer):
    additional_sports = serializers.ListField(
        child=serializers.ChoiceField(choices=SPORTS), required=False, max_length=len(SPORTS)
    )
    views = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta:
        model = Profile
        fields = [
            "display_name",
            "time_zone",
            "distance_unit",
            "weight_unit",
            "swim_unit",
            "week_start",
            "goal",
            "threshold_hr",
            "max_hr",
            "birth_year",
            "primary_sport",
            "additional_sports",
            "powerlifting_emphasis",
            "setup_complete",
            "views",
        ]

    def validate_display_name(self, value):
        return value.strip()

    def validate_goal(self, value):
        return value.strip()

    def validate_threshold_hr(self, value):
        if value is not None and not 100 <= value <= 220:
            raise serializers.ValidationError("Enter a threshold heart rate between 100 and 220 bpm.")
        return value

    def validate_birth_year(self, value):
        if value is None:
            return value
        this_year = timezone.now().year
        if value > this_year - MIN_AGE:
            raise serializers.ValidationError(f"Baseline is for athletes {MIN_AGE} and over.")
        if value < this_year - MAX_AGE:
            raise serializers.ValidationError("Enter the year you were born.")
        return value

    def validate_max_hr(self, value):
        if value is not None and not 120 <= value <= 230:
            raise serializers.ValidationError("Enter a maximum heart rate between 120 and 230 bpm.")
        return value

    def validate(self, attrs):
        threshold = attrs.get("threshold_hr", self.instance.threshold_hr if self.instance else None)
        maximum = attrs.get("max_hr", self.instance.max_hr if self.instance else None)
        if threshold and maximum and threshold >= maximum:
            raise serializers.ValidationError({"threshold_hr": "Threshold heart rate has to be below your maximum."})
        return self._validate_sports(attrs)

    def _validate_sports(self, attrs):
        primary = attrs.get("primary_sport", self.instance.primary_sport if self.instance else "")
        additional = attrs.get("additional_sports", self.instance.additional_sports if self.instance else [])
        if additional and not primary:
            raise serializers.ValidationError({"primary_sport": "Choose a main sport before adding others."})
        attrs["additional_sports"] = normalize_additional_sports(primary, additional)
        return attrs


def account_payload(user) -> dict:
    """The signed-in account as the frontend sees it."""
    return {
        "email": user.email,
        "date_joined": user.date_joined,
        "profile": ProfileSerializer(Profile.for_user(user)).data,
    }
