from django.urls import path

from . import views

api_urlpatterns = [
    path("auth/signup/", views.SignupView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/password-reset/", views.PasswordResetRequestView.as_view()),
    path("account/", views.AccountView.as_view()),
    path("account/export/", views.AccountExportView.as_view()),
    path("profile/", views.ProfileView.as_view()),
]

# Opened in a browser from the reset email.
page_urlpatterns = [
    path("reset-password/done/", views.PasswordResetCompletePage.as_view(), name="password_reset_complete"),
    path("reset-password/<uidb64>/<token>/", views.PasswordResetConfirmPage.as_view(), name="password_reset_confirm"),
]
