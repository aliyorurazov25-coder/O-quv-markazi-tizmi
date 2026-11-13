from django.urls import path

from center.views import admin_panel as v

app_name = "panel"

urlpatterns = [
    path("", v.dashboard, name="dashboard"),
    path("subjects/", v.subjects, name="subjects"),
    path("subjects/new/", v.subject_edit, name="subject_create"),
    path("subjects/<int:pk>/edit/", v.subject_edit, name="subject_edit"),
    path("subjects/<int:pk>/delete/", v.subject_delete, name="subject_delete"),
    path("courses/", v.courses, name="courses"),
    path("courses/new/", v.course_edit, name="course_create"),
    path("courses/<int:pk>/edit/", v.course_edit, name="course_edit"),
    path("teachers/", v.teachers, name="teachers"),
    path("teachers/new/", v.teacher_edit, name="teacher_create"),
    path("teachers/<int:pk>/edit/", v.teacher_edit, name="teacher_edit"),
    path("teachers/<int:pk>/toggle/", v.teacher_toggle, name="teacher_toggle"),
    path("groups/", v.groups, name="groups"),
    path("groups/new/", v.group_edit, name="group_create"),
    path("groups/<int:pk>/", v.group_detail, name="group_detail"),
    path("groups/<int:pk>/edit/", v.group_edit, name="group_edit"),
    path("groups/<int:pk>/archive/", v.group_archive, name="group_archive"),
    path("students/", v.students, name="students"),
    path("students/new/", v.student_edit, name="student_create"),
    path("students/<int:pk>/", v.student_detail, name="student_detail"),
    path("students/<int:pk>/edit/", v.student_edit, name="student_edit"),
    path("students/<int:pk>/toggle/", v.student_toggle, name="student_toggle"),
    path("students/<int:pk>/groups.json", v.student_groups_json, name="student_groups_json"),
    path("enrollments/", v.enrollments, name="enrollments"),
    path("enrollments/<int:pk>/finish/", v.enrollment_finish, name="enrollment_finish"),
    path("enrollments/<int:pk>/<str:decision>/", v.enrollment_decide, name="enrollment_decide"),
    path("payments/", v.payments, name="payments"),
    path("payments/new/", v.payment_create, name="payment_create"),
    path("payments/<int:pk>/", v.payment_receipt, name="payment_receipt"),
    path("payments/<int:pk>/cancel/", v.payment_cancel, name="payment_cancel"),
    path("debts/", v.debts, name="debts"),
    path("attendance/", v.attendance, name="attendance"),
    path("audit/", v.audit_log, name="audit"),
]
