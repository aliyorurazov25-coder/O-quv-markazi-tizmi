from django.urls import path

from center.views import teacher_panel as v

app_name = "teacher"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("groups/<int:pk>/", v.group_detail, name="group_detail"),
    path("attendance/", v.attendance, name="attendance"),
]
