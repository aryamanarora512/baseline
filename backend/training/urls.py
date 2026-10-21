from django.urls import path

from . import views

urlpatterns = [
    path("activities/", views.ActivityListView.as_view()),
    path("activities/<int:pk>/", views.ActivityDetailView.as_view()),
    path("imports/fit/preview/", views.FitPreviewView.as_view()),
    path("imports/fit/", views.FitImportView.as_view()),
    path("progress/", views.ProgressView.as_view()),
    path("progress/week/", views.ProgressWeekView.as_view()),
]
