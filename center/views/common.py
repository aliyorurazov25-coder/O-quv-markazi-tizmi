"""Barcha panellar uchun umumiy yordamchilar: rol tekshiruvi, sahifalash, davomat varag'i."""
from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.models import User
from center.models import Attendance, Course, Enrollment, Group, Subject
from center.services import attendance as att
from center.services.audit import audit

ROLE_HOME = {"admin": "panel:dashboard", "teacher": "teacher:dashboard", "student": "student:dashboard"}


def home(request):
    """Asosiy sahifa (Landing page): kurslar va guruhlar kartochka ko'rinishida."""
    subject_id = int_param(request.GET.get("subject"))
    q = request.GET.get("q", "").strip()

    subjects = Subject.objects.filter(is_active=True).order_by("name")

    groups_qs = (
        Group.objects.filter(is_archived=False, course__is_active=True)
        .select_related("course__subject", "teacher")
        .annotate(active_students=Count("enrollments", filter=Q(enrollments__status=Enrollment.Status.ACTIVE)))
        .order_by("course__subject__name", "course__name", "name")
    )
    if subject_id:
        groups_qs = groups_qs.filter(course__subject_id=subject_id)
    if q:
        groups_qs = groups_qs.filter(
            Q(course__name__icontains=q)
            | Q(course__subject__name__icontains=q)
            | Q(course__description__icontains=q)
            | Q(name__icontains=q)
            | Q(teacher__full_name__icontains=q)
        )

    my_status = {}
    if request.user.is_authenticated and request.user.role == "student":
        my_status = dict(
            request.user.enrollments.filter(
                status__in=[Enrollment.Status.PENDING, Enrollment.Status.ACTIVE]
            ).values_list("group_id", "status")
        )

    groups = list(groups_qs)
    for g in groups:
        g.my_status = my_status.get(g.pk)
        g.is_full = g.active_students >= g.capacity

    courses_with_groups = {g.course_id for g in groups}
    other_courses_qs = (
        Course.objects.filter(is_active=True)
        .exclude(pk__in=courses_with_groups)
        .select_related("subject")
        .order_by("subject__name", "name")
    )
    if subject_id:
        other_courses_qs = other_courses_qs.filter(subject_id=subject_id)
    if q:
        other_courses_qs = other_courses_qs.filter(
            Q(name__icontains=q) | Q(subject__name__icontains=q) | Q(description__icontains=q)
        )
    other_courses = list(other_courses_qs)

    stats = {
        "courses_count": Course.objects.filter(is_active=True).count(),
        "subjects_count": Subject.objects.filter(is_active=True).count(),
        "teachers_count": User.objects.filter(role="teacher", is_active=True).count(),
        "students_count": User.objects.filter(role="student", is_active=True).count(),
    }

    return render(
        request,
        "home.html",
        {
            "groups": groups,
            "other_courses": other_courses,
            "subjects": subjects,
            "selected_subject": str(subject_id or ""),
            "q": q,
            "stats": stats,
            "status_labels": dict(Enrollment.Status.choices),
            "nav_items": None,
        },
    )


def role_required(*roles):
    """Faqat ko'rsatilgan rollarga ruxsat. Boshqa rol — 403."""

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


admin_required = role_required("admin")
teacher_required = role_required("teacher")
student_required = role_required("student")


def int_param(value):
    """URL parametrini xavfsiz butun songa aylantiradi. Noto'g'ri qiymat — None (500 xato o'rniga)."""
    value = str(value or "").strip()
    return int(value) if value.isdigit() and len(value) <= 9 else None


def safe_next(request, default):
    """Formadagi `next` manzili faqat shu saytga tegishli bo'lsa qaytariladi (open redirect himoyasi)."""
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def paginate(request, queryset, per_page=25):
    return Paginator(queryset, per_page).get_page(request.GET.get("page"))


def parse_date(value, default=None):
    try:
        return date.fromisoformat(value) if value else default
    except ValueError:
        return default


def error_text(exc: ValidationError) -> str:
    return " ".join(exc.messages)


def attendance_sheet(request, groups_qs, url_name, template):
    """
    Davomat sahifasi (admin va o'qituvchi uchun bir xil).
    groups_qs — foydalanuvchiga ruxsat etilgan guruhlar.
    """
    groups = list(groups_qs)
    today = timezone.localdate()
    if not groups:
        return render(request, template, {"groups": []})

    group_id = int_param(request.GET.get("group") or request.POST.get("group")) or groups[0].pk
    group = get_object_or_404(groups_qs, pk=group_id)
    day = parse_date(request.GET.get("date") or request.POST.get("date"), today)

    if request.method == "POST":
        statuses = {}
        for key, value in request.POST.items():
            if key.startswith("status_"):
                try:
                    statuses[int(key[7:])] = value
                except ValueError:
                    pass
        try:
            saved = att.save_sheet(request.user, group, day, statuses)
            audit(request, "attendance", group, f"{group} — {day:%d.%m.%Y} davomati saqlandi ({saved} o'quvchi)")
            messages.success(request, f"Davomat saqlandi: {saved} ta o'quvchi")
            return redirect(f"{request.path}?group={group.pk}&date={day.isoformat()}")
        except ValidationError as e:
            messages.error(request, error_text(e))
        except PermissionDenied:
            raise

    rows, marked = att.build_sheet(group, day)
    # Xatodan keyin forma qiymatlari saqlanib qolsin
    if request.method == "POST":
        for r in rows:
            r["status"] = request.POST.get(f"status_{r['student'].pk}", r["status"])
    try:
        att.check_editable(request.user, group, day)
        editable, reason = True, ""
    except ValidationError as e:
        editable, reason = False, error_text(e)

    return render(request, template, {
        "groups": groups, "group": group, "day": day, "today": today, "rows": rows, "marked": marked,
        "editable": editable, "reason": reason, "statuses": Attendance.Status.choices, "url_name": url_name,
    })
