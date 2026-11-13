"""O'quvchi shaxsiy kabineti."""
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from center.models import Attendance, Enrollment, Group, Subject
from center.services import attendance as att
from center.services.audit import audit
from center.services.billing import compute_balances

from .common import paginate, student_required


@student_required
def dashboard(request):
    me = request.user
    balances = compute_balances(student=me)
    active = (me.enrollments.filter(status=Enrollment.Status.ACTIVE)
              .select_related("group__course__subject", "group__teacher"))
    return render(request, "student/dashboard.html", {
        "active": active,
        "balances": balances,
        "debt": sum(b.debt for b in balances),
        "paid": sum(b.paid for b in balances),
        "rate": att.attendance_rate(Attendance.objects.filter(student=me)),
        "pending": me.enrollments.filter(status=Enrollment.Status.PENDING).count(),
    })


@student_required
def courses(request):
    subject_id = request.GET.get("subject", "")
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
        "groups": groups, "subjects": subjects, "subject_id": subject_id,
        "status_labels": dict(Enrollment.Status.choices)})


@student_required
@require_POST
def apply(request, group_id):
    group = get_object_or_404(Group, pk=group_id, is_archived=False, course__is_active=True)
    if group.free_seats <= 0:
        messages.error(request, "Bu guruhda bo'sh joy qolmagan")
        return redirect("student:courses")
    try:
        with transaction.atomic():
            e = Enrollment.objects.create(student=request.user, group=group)
    except IntegrityError:
        messages.error(request, "Siz bu guruhga allaqachon ariza topshirgansiz yoki a'zosiz")
        return redirect("student:courses")
    audit(request, "enroll_apply", e, f"{request.user} {group} guruhiga ariza topshirdi")
    messages.success(request, "Ariza yuborildi. Administrator tasdiqlashini kuting.")
    return redirect("student:courses")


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
