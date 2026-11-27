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
        "review_count": LessonProgress.objects.filter(student=me, needs_review=True,
                                                      lesson__in=_my_lessons(me)).count(),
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


def _my_subject_ids(student):
    return (student.enrollments.filter(status=Enrollment.Status.ACTIVE)
            .values_list("group__course__subject_id", flat=True).distinct())


def _my_lessons(student):
    """O'quvchi faqat faol a'zo bo'lgan fanlar/kurslarning faol darslarini ko'radi."""
    active = student.enrollments.filter(status=Enrollment.Status.ACTIVE)
    course_ids = active.values("group__course_id")
    subject_ids = active.values("group__course__subject_id")
    return (VideoLesson.objects.filter(is_active=True, subject_id__in=subject_ids)
            .filter(Q(course__isnull=True) | Q(course_id__in=course_ids))
            .select_related("subject", "course"))


def _attach_progress(student, lessons):
    """Har bir darsga o'quvchining holatini qo'shadi: is_done / needs_review."""
    rows = LessonProgress.objects.filter(student=student, lesson__in=[l.pk for l in lessons])
    state = {r.lesson_id: r for r in rows}
    for lesson in lessons:
        r = state.get(lesson.pk)
        lesson.is_done = bool(r and r.is_completed)
        lesson.needs_review = bool(r and r.needs_review)
    return lessons


def _search(qs, q):
    """Mavzu, konspekt yoki kurs nomi bo'yicha qidirish (har bir so'z alohida tekshiriladi)."""
    for word in q.split()[:5]:
        qs = qs.filter(Q(title__icontains=word) | Q(description__icontains=word) | Q(course__name__icontains=word))
    return qs


@student_required
def lessons(request):
    """Video kutubxona: fanlar kartochkalari, qidiruv va takrorlash ro'yxati."""
    me = request.user
    q = request.GET.get("q", "").strip()[:100]
    my_lessons = _my_lessons(me)

    results = None
    if q:
        results = _attach_progress(me, list(_search(my_lessons, q).order_by("subject__name", "order", "id")))

    all_lessons = _attach_progress(me, list(my_lessons.order_by("subject__name", "order", "id")))
    subjects = Subject.objects.filter(pk__in=_my_subject_ids(me)).order_by("name")
    cards = []
    for subject in subjects:
        rows = [l for l in all_lessons if l.subject_id == subject.pk]
        done = sum(1 for l in rows if l.is_done)
        cards.append({
            "subject": subject, "total": len(rows), "done": done,
            "review": sum(1 for l in rows if l.needs_review),
            "pct": round(done * 100 / len(rows)) if rows else 0,
        })
    review_list = [l for l in all_lessons if l.needs_review]
    total = len(all_lessons)
    done_total = sum(1 for l in all_lessons if l.is_done)
    return render(request, "student/lessons.html", {
        "q": q, "results": results, "cards": cards, "review_list": review_list,
        "total": total, "done": done_total, "pct": round(done_total * 100 / total) if total else 0,
    })


@student_required
def subject_lessons(request, subject_id):
    """Bitta fanning video darsligi (faqat o'quvchi o'qiyotgan fan)."""
    me = request.user
    subject = get_object_or_404(Subject, pk=subject_id, pk__in=_my_subject_ids(me))
    q = request.GET.get("q", "").strip()[:100]
    qs = _my_lessons(me).filter(subject=subject)
    if q:
        qs = _search(qs, q)
    items = _attach_progress(me, list(qs.order_by("order", "id")))
    all_count = _my_lessons(me).filter(subject=subject).count()
    done = LessonProgress.objects.filter(student=me, lesson__in=_my_lessons(me).filter(subject=subject),
                                         is_completed=True).count()
    return render(request, "student/subject_lessons.html", {
        "subject": subject, "lessons": items, "q": q, "total": all_count, "done": done,
        "pct": round(done * 100 / all_count) if all_count else 0,
    })


@student_required
def lesson_detail(request, pk):
    lesson = get_object_or_404(_my_lessons(request.user), pk=pk)
    _attach_progress(request.user, [lesson])
    siblings = list(_my_lessons(request.user).filter(subject=lesson.subject).order_by("order", "id")
                    .values_list("pk", flat=True))
    idx = siblings.index(lesson.pk)
    return render(request, "student/lesson_detail.html", {
        "lesson": lesson,
        "prev_id": siblings[idx - 1] if idx > 0 else None,
        "next_id": siblings[idx + 1] if idx + 1 < len(siblings) else None,
    })


@student_required
@require_POST
def lesson_mark(request, pk):
    """Dars holatini belgilash: done — o'rgandim, review — tushunmadim, none — belgini olib tashlash."""
    lesson = get_object_or_404(_my_lessons(request.user), pk=pk)
    status = request.POST.get("status")
    if status not in ("done", "review", "none"):
        messages.error(request, "Noto'g'ri amal")
        return redirect("student:lesson_detail", pk=lesson.pk)
    progress, _ = LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)
    progress.is_completed = status == "done"
    progress.needs_review = status == "review"
    progress.completed_at = timezone.now() if progress.is_completed else None
    progress.save(update_fields=["is_completed", "needs_review", "completed_at", "updated_at"])
    if status == "done":
        messages.success(request, f"\"{lesson.title}\" darsi o'rganildi deb belgilandi")
    elif status == "review":
        messages.info(request, f"\"{lesson.title}\" takrorlash ro'yxatiga qo'shildi. Videoni qayta ko'rib chiqing, "
                               "tushunmasangiz o'qituvchingizdan so'rang.")
    else:
        messages.info(request, f"\"{lesson.title}\" darsidan belgi olib tashlandi")
    return redirect("student:lesson_detail", pk=lesson.pk)
