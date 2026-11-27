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
    path("lessons/subject/<int:subject_id>/", v.subject_lessons, name="subject_lessons"),
    path("lessons/<int:pk>/mark/", v.lesson_mark, name="lesson_mark"),
    path("payments/", v.payments, name="payments"),
    path("payments/<int:pk>/receipt/", v.payment_receipt, name="payment_receipt"),
    path("attendance/", v.attendance, name="attendance"),
]
