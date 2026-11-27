"""Django admin — texnik xodim uchun zaxira interfeys (asosiy ish /panel/ da)."""
from django.contrib import admin

from .models import (Attendance, AuditLog, Course, Enrollment, Group, LessonProgress, Payment, Subject, TeacherProfile,
                     VideoLesson)


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active"]
    search_fields = ["name"]


@admin.register(TeacherProfile)
class TeacherProfileAdmin(admin.ModelAdmin):
    list_display = ["user"]
    filter_horizontal = ["subjects"]


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ["name", "subject", "monthly_price", "duration_months", "is_active"]
    list_filter = ["subject", "is_active"]


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = ["name", "course", "teacher", "start_date", "capacity", "is_archived"]
    list_filter = ["is_archived", "course__subject"]
    search_fields = ["name"]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ["student", "group", "status", "monthly_price", "activated_on", "ended_on"]
    list_filter = ["status"]
    search_fields = ["student__full_name", "group__name"]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["id", "student", "group", "amount", "method", "paid_on", "is_cancelled"]
    list_filter = ["method", "is_cancelled"]
    search_fields = ["student__full_name"]

    def has_delete_permission(self, request, obj=None):
        return False  # to'lovlar faqat bekor qilinadi


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ["date", "group", "student", "status"]
    list_filter = ["status", "group"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["created_at", "actor", "action", "description", "ip"]
    list_filter = ["action"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VideoLesson)
class VideoLessonAdmin(admin.ModelAdmin):
    list_display = ["title", "subject", "course", "order", "duration_minutes", "is_active"]
    list_filter = ["subject", "is_active"]
    search_fields = ["title", "description"]
    ordering = ["subject", "order"]


@admin.register(LessonProgress)
class LessonProgressAdmin(admin.ModelAdmin):
    list_display = ["student", "lesson", "is_completed", "completed_at"]
    list_filter = ["is_completed", "lesson__subject"]
    search_fields = ["student__full_name", "lesson__title"]
