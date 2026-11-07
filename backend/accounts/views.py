"""Account and profile endpoints for the iOS app, plus the password-reset web page.

Authentication uses established facilities: Django's password hashing and
signed reset tokens, and django-rest-knox per-device API tokens. The app sends
its token in an Authorization header, so there are no ambient cookies and the
JSON API needs no CSRF protection. The password-reset page is an ordinary
Django form with Django's CSRF protection.
"""

import logging

from django.contrib.auth import authenticate
from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import PasswordResetForm
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from knox.models import AuthToken
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Profile, User, normalize_email
from .serializers import (
    AccountDeleteSerializer,
    LoginSerializer,
    PasswordResetRequestSerializer,
    ProfileSerializer,
    SignupSerializer,
    account_payload,
)

logger = logging.getLogger(__name__)

hide_passwords = method_decorator(sensitive_post_parameters("password", "new_password1", "new_password2"), name="dispatch")


def signed_in_response(user, status_code=status.HTTP_200_OK) -> Response:
    """Issue a new device token. The raw token is shown once; only its hash is stored."""
    instance, token = AuthToken.objects.create(user)
    return Response(
        {"token": token, "expiry": instance.expiry, "account": account_payload(user)},
        status=status_code,
    )


@hide_passwords
class SignupView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                user = User.objects.create_user(**serializer.validated_data)
                Profile.objects.create(user=user)
        except IntegrityError:
            # Two simultaneous sign-ups with the same email: the unique constraint decides.
            return Response(
                {"email": ["An account with this email already exists. Try logging in."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        logger.info("account created user_id=%s", user.pk)
        return signed_in_response(user, status.HTTP_201_CREATED)


@hide_passwords
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            email=normalize_email(serializer.validated_data["email"]),
            password=serializer.validated_data["password"],
        )
        if user is None:
            # Same message whether the email exists or not.
            return Response(
                {"detail": "That email and password don't match an account."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return signed_in_response(user)


class LogoutView(APIView):
    """Revokes only this device's token; other signed-in devices stay signed in."""

    def post(self, request):
        request.auth.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordResetRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        form = PasswordResetForm(data={"email": serializer.validated_data["email"]})
        if form.is_valid():
            # Sends only if an active account matches; the response is identical either way.
            form.save(
                request=request,
                use_https=request.is_secure(),
                subject_template_name="accounts/password_reset_subject.txt",
                email_template_name="accounts/password_reset_email.txt",
            )
        logger.info("password reset requested")
        return Response(
            {"detail": "If an account uses that email, a reset link is on its way. The link expires in three hours."}
        )


class PasswordResetConfirmPage(auth_views.PasswordResetConfirmView):
    """Django's built-in reset form, which also signs the account out of every device."""

    template_name = "accounts/password_reset_confirm.html"
    success_url = "/reset-password/done/"

    def form_valid(self, form):
        response = super().form_valid(form)
        AuthToken.objects.filter(user=form.user).delete()
        logger.info("password reset completed user_id=%s", form.user.pk)
        return response


class PasswordResetCompletePage(auth_views.PasswordResetCompleteView):
    template_name = "accounts/password_reset_complete.html"


class ProfileView(APIView):
    def get(self, request):
        return Response(ProfileSerializer(Profile.for_user(request.user)).data)

    def patch(self, request):
        serializer = ProfileSerializer(Profile.for_user(request.user), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


@hide_passwords
class AccountView(APIView):
    def get(self, request):
        return Response(account_payload(request.user))

    def delete(self, request):
        serializer = AccountDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["password"]):
            return Response({"password": ["That password is incorrect."]}, status=status.HTTP_400_BAD_REQUEST)
        user_id = user.pk
        user.delete()  # cascades to the profile, every device token, and, later, all owned training data
        logger.info("account deleted user_id=%s", user_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AccountExportView(APIView):
    """Everything stored about the signed-in account, as a downloadable JSON file."""

    def get(self, request):
        from training.plan_service import export_payload  # training depends on accounts, not the reverse
        from training.serializers import ActivitySerializer
        from training.views import settings_for

        activities = request.user.activities.select_related("source_file").prefetch_related("sets").order_by("started_at")
        payload = {
            "format": "baseline-export",
            "format_version": 6,
            "exported_at": timezone.now(),
            "units_note": "Raw values are metres, seconds, and kilograms; 'display' fields use your profile's units.",
            "account": {"email": request.user.email, "date_joined": request.user.date_joined},
            "profile": ProfileSerializer(Profile.for_user(request.user)).data,
            "activities": ActivitySerializer(activities, many=True, context={"settings": settings_for(request.user)}).data,
            "imported_files": list(request.user.imported_files.order_by("imported_at").values(
                "file_name", "file_format", "content_hash", "size_bytes", "device", "parser_version", "imported_at")),
            "ftp_history": list(request.user.ftp_records.order_by("effective_date").values(
                "watts", "effective_date", "source", "note", "created_at")),
            "schedule": list(request.user.planned_workouts.order_by("date").values("date", "workout_key", "created_at")),
            # The planning engine's suggestions and your responses: the raw material for training your own model.
            "recommendations": list(request.user.recommendations.order_by("created_at").values(
                "created_at", "for_date", "engine_version", "rule_id", "workout_key", "alternatives", "evidence",
                "response", "chosen_workout_key", "responded_at")),
            **export_payload(request.user),
        }
        response = Response(payload)
        response["Content-Disposition"] = 'attachment; filename="baseline-export.json"'
        return response
