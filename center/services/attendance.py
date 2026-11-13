"""Davomat mantiqi — admin va o'qituvchi panellari uchun umumiy."""
from __future__ import annotations

from datetime import date

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from center.models import Attendance, Enrollment, Group


def students_on(group: Group, day: date):
    """Shu sanada guruh a'zosi bo'lgan o'quvchilar (keyin qo'shilgan yoki oldin chiqqanlar kirmaydi)."""
    enrollments = (
        Enrollment.objects.filter(group=group, activated_on__lte=day,
                                  status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.FINISHED])
        .filter(Q(ended_on__isnull=True) | Q(ended_on__gt=day))
        .select_related("student")
        .order_by("student__full_name")
    )
    seen, result = set(), []
    for e in enrollments:
        if e.student_id not in seen:
            seen.add(e.student_id)
            result.append(e.student)
    return result


def check_editable(user, group: Group, day: date) -> None:
    """Tahrirlash mumkin bo'lmasa ValidationError yoki PermissionDenied ko'taradi."""
    today = timezone.localdate()
    if day > today:
        raise ValidationError("Kelajakdagi sana uchun davomat qilib bo'lmaydi")
    if day < group.start_date:
        raise ValidationError(f"Guruh {group.start_date:%d.%m.%Y} da boshlangan — undan oldingi sanaga davomat qilib bo'lmaydi")
    if user.is_admin:
        return
    if not (user.is_teacher and group.teacher_id == user.pk):
        raise PermissionDenied
    limit = settings.ATTENDANCE_EDIT_DAYS
    if (today - day).days > limit:
        raise ValidationError(f"O'qituvchi faqat oxirgi {limit} kun davomatini tahrirlay oladi. Eski yozuvlar uchun administratorga murojaat qiling.")


def build_sheet(group: Group, day: date):
    students = students_on(group, day)
    existing = {a.student_id: a.status for a in Attendance.objects.filter(group=group, date=day)}
    return [{"student": s, "status": existing.get(s.pk, "")} for s in students], bool(existing)


@transaction.atomic
def save_sheet(user, group: Group, day: date, statuses: dict[int, str]) -> int:
    """
    statuses: {student_id: status}. Har bir o'quvchi uchun holat ANIQ tanlanishi shart —
    oldingi versiyadagi "hamma keldi" standart qiymati tasodifiy noto'g'ri saqlashga olib kelardi.
    """
    check_editable(user, group, day)
    students = students_on(group, day)
    valid = set(Attendance.Status.values)
    missing = [s.full_name for s in students if statuses.get(s.pk) not in valid]
    if missing:
        raise ValidationError("Quyidagi o'quvchilar uchun holat tanlanmagan: " + ", ".join(missing))
    for s in students:
        Attendance.objects.update_or_create(
            group=group, student=s, date=day,
            defaults={"status": statuses[s.pk], "marked_by": user},
        )
    return len(students)


def attendance_rate(qs) -> int | None:
    total = qs.count()
    if not total:
        return None
    attended = qs.filter(status__in=[Attendance.Status.PRESENT, Attendance.Status.LATE]).count()
    return round(attended * 100 / total)
