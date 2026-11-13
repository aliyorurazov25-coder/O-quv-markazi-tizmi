from django.urls import path

from center.views import student_panel as v

app_name = "student"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("courses/", v.courses, name="courses"),
    path("courses/<int:group_id>/apply/", v.apply, name="apply"),
    path("payments/", v.payments, name="payments"),
    path("attendance/", v.attendance, name="attendance"),
]
