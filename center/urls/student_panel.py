from django.urls import path

from center.views import student_panel as v

app_name = "student"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("courses/", v.courses, name="courses"),
    path("courses/<int:group_id>/apply/", v.apply, name="apply"),
    path("applications/<int:pk>/cancel/", v.application_cancel, name="application_cancel"),
    path("lessons/", v.lessons, name="lessons"),
    path("lessons/<int:pk>/", v.lesson_detail, name="lesson_detail"),
    path("lessons/<int:pk>/done/", v.lesson_toggle, name="lesson_toggle"),
    path("payments/", v.payments, name="payments"),
    path("payments/<int:pk>/receipt/", v.payment_receipt, name="payment_receipt"),
    path("attendance/", v.attendance, name="attendance"),
]
