from django.urls import path

from . import views, views_planning

urlpatterns = [
    path("activities/", views.ActivityListView.as_view()),
    path("activities/<int:pk>/", views.ActivityDetailView.as_view()),
    path("imports/fit/preview/", views.FitPreviewView.as_view()),
    path("imports/fit/", views.FitImportView.as_view()),
    path("progress/", views.ProgressView.as_view()),
    path("progress/week/", views.ProgressWeekView.as_view()),
    path("activities/<int:pk>/analysis/", views_planning.AnalysisView.as_view()),
    path("ftp/", views_planning.FtpView.as_view()),
    path("ftp/<int:pk>/", views_planning.FtpDetailView.as_view()),
    path("workouts/<str:key>/", views_planning.WorkoutView.as_view()),
    path("next-workout/", views_planning.NextWorkoutView.as_view()),
    path("recommendations/<int:pk>/response/", views_planning.RecommendationResponseView.as_view()),
    path("schedule/", views_planning.ScheduleView.as_view()),
    path("schedule/<int:pk>/", views_planning.ScheduleDetailView.as_view()),
]
