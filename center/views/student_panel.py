"""O'quvchi shaxsiy kabineti."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from center.models import Attendance, Enrollment, Group, LessonProgress, Payment, Subject, VideoLesson
from center.services import attendance as att
from center.services.audit import audit
from center.services.billing import compute_balances

from .common import int_param, paginate, safe_next, student_required


@student_required
def dashboard(request):
    me = request.user
    balances = compute_balances(student=me)
    active = (me.enrollments.filter(status=Enrollment.Status.ACTIVE)
              .select_related("group__course__subject", "group__teacher"))
    pending_enrollments = (me.enrollments.filter(status=Enrollment.Status.PENDING)
                           .select_related("group__course__subject", "group__teacher"))
    past_enrollments = (me.enrollments.filter(status__in=[Enrollment.Status.FINISHED, Enrollment.Status.REJECTED])
                        .select_related("group__course__subject", "group__teacher"))
    return render(request, "student/dashboard.html", {
        "active": active,
        "pending_enrollments": pending_enrollments,
        "past_enrollments": past_enrollments,
        "balances": balances,
        "debt": sum(b.debt for b in balances),
        "paid": sum(b.paid for b in balances),
        "rate": att.attendance_rate(Attendance.objects.filter(student=me)),
        "pending": pending_enrollments.count(),
    })


@student_required
def courses(request):
    subject_id = int_param(request.GET.get("subject"))
    groups = (Group.objects.filter(is_archived=False, course__is_active=True)
              .select_related("course__subject", "teacher")
              .annotate(active_students=Count("enrollments", filter=Q(enrollments__status="active")))
              .order_by("course__subject__name", "course__name", "name"))
    if subject_id:
        groups = groups.filter(course__subject_id=subject_id)
    my_status = dict(request.user.enrollments.filter(status__in=["pending", "active"]).values_list("group_id", "status"))
    groups = list(groups)
    for g in groups:
        g.my_status = my_status.get(g.pk)
        g.is_full = g.active_students >= g.capacity
    subjects = Subject.objects.filter(is_active=True, courses__groups__is_archived=False).distinct()
    return render(request, "student/courses.html", {
        "groups": groups, "subjects": subjects, "subject_id": str(subject_id or ""),
        "status_labels": dict(Enrollment.Status.choices)})


@student_required
@require_POST
def apply(request, group_id):
    group = get_object_or_404(Group, pk=group_id, is_archived=False, course__is_active=True)
    next_url = safe_next(request, "student:courses")
    if group.free_seats <= 0:
        messages.error(request, "Bu guruhda bo'sh joy qolmagan")
        return redirect(next_url)
    try:
        with transaction.atomic():
            e = Enrollment.objects.create(student=request.user, group=group)
    except IntegrityError:
        messages.error(request, "Siz bu guruhga allaqachon ariza topshirgansiz yoki a'zosiz")
        return redirect(next_url)
    audit(request, "enroll_apply", e, f"{request.user} {group} guruhiga ariza topshirdi")
    messages.success(request, "Ariza yuborildi. Administrator tasdiqlashini kuting.")
    return redirect(next_url)


@student_required
def payments(request):
    me = request.user
    balances = compute_balances(student=me)
    return render(request, "student/payments.html", {
        "balances": balances,
        "debt": sum(b.debt for b in balances),
        "payments": paginate(request, me.payments.filter(is_cancelled=False).select_related("group")),
    })


@student_required
def attendance(request):
    qs = Attendance.objects.filter(student=request.user).select_related("group")
    return render(request, "student/attendance.html", {
        "page": paginate(request, qs, 30),
        "rate": att.attendance_rate(qs),
        "attended": qs.filter(status__in=["present", "late"]).count(),
        "missed": qs.filter(status="absent").count(),
        "excused": qs.filter(status="excused").count(),
    })


@student_required
def payment_receipt(request, pk):
    p = get_object_or_404(Payment.objects.select_related("student", "group__course", "received_by"),
                          pk=pk, student=request.user)
    return render(request, "panel/receipt.html", {"p": p})


@student_required
@require_POST
def application_cancel(request, pk):
    e = get_object_or_404(Enrollment.objects.select_related("group"), pk=pk, student=request.user,
                          status=Enrollment.Status.PENDING)
    group_name = str(e.group)
    e.delete()
    audit(request, "enroll_cancel", None, f"{request.user} {group_name} guruhiga topshirgan arizasini bekor qildi")
    messages.success(request, f"\"{group_name}\" guruhiga topshirilgan ariza bekor qilindi")
    return redirect("student:dashboard")


def _my_lessons(student):
    """O'quvchi faqat faol a'zo bo'lgan fanlar/kurslarning faol darslarini ko'radi."""
    active = student.enrollments.filter(status=Enrollment.Status.ACTIVE)
    course_ids = active.values("group__course_id")
    subject_ids = active.values("group__course__subject_id")
    return (VideoLesson.objects.filter(is_active=True, subject_id__in=subject_ids)
            .filter(Q(course__isnull=True) | Q(course_id__in=course_ids))
            .select_related("subject", "course"))


@student_required
def lessons(request):
    items = list(_my_lessons(request.user).order_by("subject__name", "order", "id"))
    done = set(LessonProgress.objects.filter(student=request.user, is_completed=True,
                                             lesson__in=items).values_list("lesson_id", flat=True))
    by_subject = {}
    for lesson in items:
        lesson.is_done = lesson.pk in done
        by_subject.setdefault(lesson.subject, []).append(lesson)
    sections = []
    for subject, rows in by_subject.items():
        completed = sum(1 for r in rows if r.is_done)
        sections.append({"subject": subject, "lessons": rows, "done": completed,
                         "pct": round(completed * 100 / len(rows))})
    total = len(items)
    return render(request, "student/lessons.html", {
        "sections": sections, "total": total, "done": len(done),
        "pct": round(len(done) * 100 / total) if total else 0})


@student_required
def lesson_detail(request, pk):
    lesson = get_object_or_404(_my_lessons(request.user), pk=pk)
    progress = LessonProgress.objects.filter(student=request.user, lesson=lesson).first()
    siblings = list(_my_lessons(request.user).filter(subject=lesson.subject).order_by("order", "id")
                    .values_list("pk", flat=True))
    idx = siblings.index(lesson.pk)
    return render(request, "student/lesson_detail.html", {
        "lesson": lesson,
        "is_done": bool(progress and progress.is_completed),
        "prev_id": siblings[idx - 1] if idx > 0 else None,
        "next_id": siblings[idx + 1] if idx + 1 < len(siblings) else None,
    })


@student_required
@require_POST
def lesson_toggle(request, pk):
    lesson = get_object_or_404(_my_lessons(request.user), pk=pk)
    progress, _ = LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)
    progress.is_completed = not progress.is_completed
    progress.completed_at = timezone.now() if progress.is_completed else None
    progress.save(update_fields=["is_completed", "completed_at", "updated_at"])
    if progress.is_completed:
        messages.success(request, f"\"{lesson.title}\" darsi o'rganildi deb belgilandi")
    else:
        messages.info(request, f"\"{lesson.title}\" darsidan belgi olib tashlandi")
    return redirect("student:lesson_detail", pk=lesson.pk)
