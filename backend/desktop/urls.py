from django.urls import path

from . import views

urlpatterns = [path("sample-athlete/", views.SampleAthleteView.as_view())]
