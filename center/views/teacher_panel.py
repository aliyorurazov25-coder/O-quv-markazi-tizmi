"""O'qituvchi paneli: faqat o'ziga biriktirilgan guruhlar."""
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, render

from center.models import Attendance, Enrollment
from center.services import attendance as att

from .common import attendance_sheet, teacher_required


def _my_groups(request):
    return request.user.teaching_groups.filter(is_archived=False).select_related("course__subject")


@teacher_required
def dashboard(request):
    groups = _my_groups(request).annotate(
        active_students=Count("enrollments", filter=Q(enrollments__status="active"), distinct=True),
        last_lesson=Max("attendance__date"),
    )
    profile = getattr(request.user, "teacher_profile", None)
    return render(request, "teacher/dashboard.html", {
        "groups": groups,
        "total_students": sum(g.active_students for g in groups),
        "subjects": profile.subjects.all() if profile else [],
    })


@teacher_required
def group_detail(request, pk):
    group = get_object_or_404(_my_groups(request), pk=pk)
    enrollments = (group.enrollments.filter(status=Enrollment.Status.ACTIVE).select_related("student")
                   .order_by("student__full_name"))
    rows = [{"student": e.student, "since": e.activated_on,
             "rate": att.attendance_rate(Attendance.objects.filter(group=group, student=e.student))}
            for e in enrollments]
    recent = (Attendance.objects.filter(group=group).values("date")
              .annotate(total=Count("id"), came=Count("id", filter=Q(status__in=["present", "late"])))
              .order_by("-date")[:10])
    return render(request, "teacher/group_detail.html", {"group": group, "rows": rows, "recent": recent})


@teacher_required
def attendance(request):
    return attendance_sheet(request, _my_groups(request), "teacher:attendance", "teacher/attendance.html")
