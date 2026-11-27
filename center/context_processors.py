from django.conf import settings
from django.urls import reverse

ADMIN_NAV = [
    ("panel:dashboard", "Bosh sahifa"),
    ("panel:enrollments", "Arizalar"),
    ("panel:students", "O'quvchilar"),
    ("panel:groups", "Guruhlar"),
    ("panel:subjects", "Fanlar"),
    ("panel:courses", "Kurslar"),
    ("panel:lessons", "Video darslar"),
    ("panel:teachers", "O'qituvchilar"),
    ("panel:payments", "To'lovlar"),
    ("panel:debts", "Qarzdorlar"),
    ("panel:attendance", "Davomat"),
    ("panel:audit", "Audit jurnali"),
    ("accounts:profile", "Profil"),
]
TEACHER_NAV = [
    ("teacher:dashboard", "Guruhlarim"),
    ("teacher:attendance", "Davomat"),
    ("accounts:profile", "Profil"),
]
STUDENT_NAV = [
    ("student:dashboard", "Bosh sahifa"),
    ("student:courses", "Kurslar"),
    ("student:lessons", "Video darslar"),
    ("student:payments", "To'lovlarim"),
    ("student:attendance", "Davomatim"),
    ("accounts:profile", "Profil"),
]


def navigation(request):
    user = getattr(request, "user", None)
    ctx = {"CENTER_NAME": settings.CENTER_NAME}
    if not user or not user.is_authenticated:
        return ctx
    nav = {"admin": ADMIN_NAV, "teacher": TEACHER_NAV, "student": STUDENT_NAV}.get(user.role, [])
    items = []
    for name, label in nav:
        url = reverse(name)
        # Bosh sahifa faqat aniq mos kelganda faol; qolganlari prefiks bo'yicha
        exact = name.endswith("dashboard")
        active = request.path == url if exact else request.path.startswith(url)
        items.append({"url": url, "label": label, "active": active, "key": name})
    if user.is_admin:
        from center.models import Enrollment

        pending = Enrollment.objects.filter(status=Enrollment.Status.PENDING).count()
        for it in items:
            if it["key"] == "panel:enrollments":
                it["badge"] = pending
    ctx["nav_items"] = items
    ctx["role_label"] = user.get_role_display()
    return ctx
