from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from accounts.urls import api_urlpatterns, page_urlpatterns

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include(api_urlpatterns)),
    path("api/", include("training.urls")),
    path("api/", include("coach.urls")),
    *page_urlpatterns,
]

if settings.DESKTOP:  # the Mac app's sample athlete; a deployed API doesn't have this address
    urlpatterns.append(path("api/desktop/", include("desktop.urls")))
