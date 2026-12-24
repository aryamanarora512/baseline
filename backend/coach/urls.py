from django.urls import path

from . import views

urlpatterns = [
    path("coach/", views.CoachStatusView.as_view()),
    path("coach/message/", views.CoachMessageView.as_view()),
    path("coach/move/", views.CoachMoveView.as_view()),
    path("coach/proposals/<int:pk>/approve/", views.ProposalActionView.as_view(action_name="approve")),
    path("coach/proposals/<int:pk>/decline/", views.ProposalActionView.as_view(action_name="decline")),
    path("coach/proposals/<int:pk>/undo/", views.ProposalActionView.as_view(action_name="undo")),
    path("coach/onboarding/", views.OnboardingScriptView.as_view()),
    path("coach/onboarding/answer/", views.OnboardingAnswerView.as_view()),
    path("coach/onboarding/interpret/", views.OnboardingInterpretView.as_view()),
]
