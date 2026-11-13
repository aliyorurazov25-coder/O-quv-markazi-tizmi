"""Barcha panellar uchun umumiy yordamchilar: rol tekshiruvi, sahifalash, davomat varag'i."""
from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from center.models import Attendance
from center.services import attendance as att
from center.services.audit import audit

ROLE_HOME = {"admin": "panel:dashboard", "teacher": "teacher:dashboard", "student": "student:dashboard"}


def home(request):
    if not request.user.is_authenticated:
        return redirect("accounts:login")
    return redirect(ROLE_HOME.get(request.user.role, "accounts:login"))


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

    group_id = request.GET.get("group") or request.POST.get("group") or groups[0].pk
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
