from django.contrib import admin
from django.urls import include, path

from center.views.common import home

admin.site.site_header = "O'quv markazi — texnik boshqaruv"

urlpatterns = [
    path("", home, name="home"),
    path("accounts/", include("accounts.urls")),
    path("panel/", include("center.urls.admin_panel")),
    path("teacher/", include("center.urls.teacher_panel")),
    path("cabinet/", include("center.urls.student_panel")),
    path("django-admin/", admin.site.urls),
]
