"""Admin panel."""
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.db.models.deletion import ProtectedError
from django.db.models.functions import TruncMonth
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from center.forms import (AddStudentToGroupForm, ApproveEnrollmentForm, CancelPaymentForm, CourseForm, EnrollStudentForm,
                          GroupForm, PaymentForm, StudentForm, SubjectForm, TeacherForm, VideoLessonForm)
from center.models import Attendance, AuditLog, Course, Enrollment, Group, Payment, Subject, VideoLesson
from center.services import attendance as att
from center.services.audit import audit
from center.services.billing import compute_balances, debt_by_student

from . import exports
from .common import admin_required, attendance_sheet, error_text, int_param, paginate, parse_date, safe_next


def _form_page(request, form, *, title, back, success, action, description):
    """Yaratish/tahrirlash sahifalari uchun umumiy oqim."""
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        audit(request, action, obj, description(obj))
        messages.success(request, success)
        return redirect(back)
    return render(request, "panel/form.html", {"form": form, "title": title, "back": back})


# =============================== DASHBOARD ===============================
@admin_required
def dashboard(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    valid = Payment.objects.filter(is_cancelled=False)
    balances = compute_balances(today=today)
    debts = [b for b in balances if b.debt > 0]

    six_months_ago = (month_start - timedelta(days=150)).replace(day=1)
    monthly = list(valid.filter(paid_on__gte=six_months_ago).annotate(m=TruncMonth("paid_on"))
                   .values("m").annotate(total=Sum("amount")).order_by("m"))
    peak = max((m["total"] for m in monthly), default=0) or 1
    for m in monthly:
        m["pct"] = max(2, round(m["total"] * 100 / peak))
        m["short"] = f"{m['total'] / 1_000_000:.1f}M" if m["total"] >= 100_000 else f"{m['total'] // 1000}K"

    ctx = {
        "stats": {
            "students": User.objects.filter(role=User.Role.STUDENT, is_active=True).count(),
            "groups": Group.objects.filter(is_archived=False).count(),
            "subjects": Subject.objects.filter(is_active=True).count(),
            "courses": Course.objects.filter(is_active=True).count(),
            "teachers": User.objects.filter(role=User.Role.TEACHER, is_active=True).count(),
            "pending": Enrollment.objects.filter(status=Enrollment.Status.PENDING).count(),
            "month_income": valid.filter(paid_on__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
            "today_income": valid.filter(paid_on=today).aggregate(s=Sum("amount"))["s"] or 0,
            "total_debt": sum(b.debt for b in debts),
            "debtors": len({b.student.pk for b in debts}),
        },
        "monthly": monthly,
        "recent_payments": valid.select_related("student", "group")[:6],
        "top_debts": sorted(debts, key=lambda b: -b.debt)[:6],
    }
    return render(request, "panel/dashboard.html", ctx)


# =============================== FANLAR ===============================
@admin_required
def subjects(request):
    qs = Subject.objects.annotate(
        course_count=Count("courses", distinct=True),
        teacher_count=Count("teachers", distinct=True),
        lesson_count=Count("video_lessons", distinct=True),
        student_count=Count("courses__groups__enrollments", filter=Q(courses__groups__enrollments__status="active"), distinct=True),
    )
    return render(request, "panel/subjects.html", {"subjects": qs})


@admin_required
def subject_edit(request, pk=None):
    obj = get_object_or_404(Subject, pk=pk) if pk else None
    form = SubjectForm(request.POST or None, instance=obj)
    return _form_page(request, form, title="Fanni tahrirlash" if obj else "Yangi fan", back=reverse("panel:subjects"),
                      success="Fan saqlandi", action="subject_save", description=lambda o: f"Fan saqlandi: {o}")


@admin_required
@require_POST
def subject_delete(request, pk):
    obj = get_object_or_404(Subject, pk=pk)
    try:
        name = str(obj)
        obj.delete()
        audit(request, "subject_delete", None, f"Fan o'chirildi: {name}")
        messages.success(request, f"\"{name}\" fani o'chirildi")
    except ProtectedError:
        messages.error(request, "Bu fanga kurslar yoki video darslar bog'langan — o'chirib bo'lmaydi. "
                                "Uni nofaol qilishingiz mumkin.")
    return redirect("panel:subjects")


# =============================== KURSLAR ===============================
@admin_required
def courses(request):
    qs = Course.objects.select_related("subject").annotate(
        group_count=Count("groups", filter=Q(groups__is_archived=False)))
    subject_id = int_param(request.GET.get("subject"))
    if subject_id:
        qs = qs.filter(subject_id=subject_id)
    return render(request, "panel/courses.html", {
        "courses": qs, "subjects": Subject.objects.all(), "subject_id": str(subject_id or "")})


@admin_required
def course_edit(request, pk=None):
    obj = get_object_or_404(Course, pk=pk) if pk else None
    form = CourseForm(request.POST or None, instance=obj, initial={"subject": int_param(request.GET.get("subject"))})
    return _form_page(request, form, title="Kursni tahrirlash" if obj else "Yangi kurs", back=reverse("panel:courses"),
                      success="Kurs saqlandi", action="course_save",
                      description=lambda o: f"Kurs saqlandi: {o}, narx {o.monthly_price}")


@admin_required
@require_POST
def course_delete(request, pk):
    obj = get_object_or_404(Course, pk=pk)
    try:
        name = str(obj)
        obj.delete()
        audit(request, "course_delete", None, f"Kurs o'chirildi: {name}")
        messages.success(request, f"\"{name}\" kursi o'chirildi")
    except ProtectedError:
        messages.error(request, "Bu kursga guruhlar bog'langan — o'chirib bo'lmaydi. Uni nofaol qilishingiz mumkin.")
    return redirect("panel:courses")


# =============================== O'QITUVCHILAR ===============================
@admin_required
def teachers(request):
    qs = (User.objects.filter(role=User.Role.TEACHER)
          .select_related("teacher_profile").prefetch_related("teacher_profile__subjects")
          .annotate(group_count=Count("teaching_groups", filter=Q(teaching_groups__is_archived=False)))
          .order_by("-is_active", "full_name"))
    return render(request, "panel/teachers.html", {"teachers": qs})


@admin_required
def teacher_edit(request, pk=None):
    obj = get_object_or_404(User, pk=pk, role=User.Role.TEACHER) if pk else None
    form = TeacherForm(request.POST or None, instance=obj)
    return _form_page(request, form, title="O'qituvchini tahrirlash" if obj else "Yangi o'qituvchi",
                      back=reverse("panel:teachers"), success="O'qituvchi saqlandi", action="teacher_save",
                      description=lambda o: f"O'qituvchi saqlandi: {o}")


@admin_required
@require_POST
def teacher_toggle(request, pk):
    t = get_object_or_404(User, pk=pk, role=User.Role.TEACHER)
    if t.is_active:
        active_groups = t.teaching_groups.filter(is_archived=False).count()
        if active_groups:
            messages.error(request, f"{t} da {active_groups} ta faol guruh bor. Avval guruhlarni boshqa o'qituvchiga o'tkazing.")
            return redirect("panel:teachers")
    t.is_active = not t.is_active
    t.save(update_fields=["is_active"])
    audit(request, "teacher_toggle", t, f"O'qituvchi {'faollashtirildi' if t.is_active else 'nofaol qilindi'}: {t}")
    messages.success(request, f"{t} {'faollashtirildi' if t.is_active else 'nofaol qilindi — tizimga kira olmaydi'}")
    return redirect("panel:teachers")


@admin_required
@require_POST
def teacher_delete(request, pk):
    t = get_object_or_404(User, pk=pk, role=User.Role.TEACHER)
    try:
        name = str(t)
        profile = getattr(t, "teacher_profile", None)
        with transaction.atomic():
            if profile:
                profile.delete()
            t.delete()
        audit(request, "teacher_delete", None, f"O'qituvchi o'chirildi: {name}")
        messages.success(request, f"\"{name}\" o'qituvchisi o'chirildi")
    except ProtectedError:
        messages.error(request, "Bu o'qituvchiga guruhlar biriktirilgan yoki tarixi mavjud — o'chirib bo'lmaydi. Uni nofaol qilishingiz mumkin.")
    return redirect("panel:teachers")


# =============================== GURUHLAR ===============================
@admin_required
def groups(request):
    show = request.GET.get("show", "active")
    qs = Group.objects.select_related("course__subject", "teacher").annotate(
        active_students=Count("enrollments", filter=Q(enrollments__status="active")))
    qs = qs.filter(is_archived=(show == "archived"))
    teacher_id = int_param(request.GET.get("teacher"))
    if teacher_id:
        qs = qs.filter(teacher_id=teacher_id)
    return render(request, "panel/groups.html", {
        "groups": qs, "show": show, "teachers": User.objects.filter(role=User.Role.TEACHER),
        "teacher_id": str(teacher_id or "")})


@admin_required
def group_edit(request, pk=None):
    obj = get_object_or_404(Group, pk=pk) if pk else None
    form = GroupForm(request.POST or None, instance=obj)
    back = reverse("panel:group_detail", args=[obj.pk]) if obj else reverse("panel:groups")
    return _form_page(request, form, title="Guruhni tahrirlash" if obj else "Yangi guruh", back=back,
                      success="Guruh saqlandi", action="group_save", description=lambda o: f"Guruh saqlandi: {o}")


@admin_required
def group_detail(request, pk):
    group = get_object_or_404(Group.objects.select_related("course__subject", "teacher"), pk=pk)
    add_form = AddStudentToGroupForm(group, request.POST or None)
    if request.method == "POST" and add_form.is_valid():
        student = add_form.cleaned_data["student"]
        price = add_form.cleaned_data["monthly_price"]
        try:
            with transaction.atomic():
                e = Enrollment.objects.create(student=student, group=group, note="Admin tomonidan qo'shildi")
                e.transition(Enrollment.Status.ACTIVE, monthly_price=price)
            audit(request, "enroll_add", e, f"{student} → {group} guruhiga qo'shildi (narx {e.monthly_price})")
            messages.success(request, f"{student} guruhga qo'shildi")
            return redirect("panel:group_detail", pk=group.pk)
        except ValidationError as ex:
            messages.error(request, error_text(ex))

    active = (group.enrollments.filter(status=Enrollment.Status.ACTIVE).select_related("student")
              .order_by("student__full_name"))
    balances = {b.student.pk: b for b in compute_balances(group=group)}
    rows = []
    for e in active:
        rate = att.attendance_rate(Attendance.objects.filter(group=group, student=e.student))
        rows.append({"e": e, "balance": balances.get(e.student_id), "rate": rate})
    history = group.enrollments.exclude(status=Enrollment.Status.ACTIVE).select_related("student")[:50]
    recent_lessons = (Attendance.objects.filter(group=group).values("date")
                      .annotate(total=Count("id"), came=Count("id", filter=Q(status__in=["present", "late"])))
                      .order_by("-date")[:10])
    return render(request, "panel/group_detail.html", {
        "group": group, "rows": rows, "history": history, "add_form": add_form, "recent_lessons": recent_lessons})


@admin_required
@require_POST
def enrollment_finish(request, pk):
    e = get_object_or_404(Enrollment.objects.select_related("student", "group"), pk=pk)
    try:
        e.transition(Enrollment.Status.FINISHED)
        audit(request, "enroll_finish", e, f"{e.student} {e.group} guruhidan chiqarildi")
        messages.success(request, f"{e.student} guruhdan chiqarildi. Qarz hisobi shu kun bilan to'xtadi.")
    except ValidationError as ex:
        messages.error(request, error_text(ex))
    return redirect(safe_next(request, reverse("panel:group_detail", args=[e.group_id])))


@admin_required
@require_POST
def group_archive(request, pk):
    group = get_object_or_404(Group, pk=pk)
    with transaction.atomic():
        if not group.is_archived:
            finished = 0
            for e in group.enrollments.filter(status=Enrollment.Status.ACTIVE):
                e.transition(Enrollment.Status.FINISHED)
                finished += 1
            group.enrollments.filter(status=Enrollment.Status.PENDING).update(status=Enrollment.Status.REJECTED)
            group.is_archived = True
            msg = f"Guruh arxivlandi, {finished} ta a'zolik yakunlandi"
        else:
            group.is_archived = False
            msg = "Guruh arxivdan chiqarildi"
        group.save(update_fields=["is_archived", "updated_at"])
    audit(request, "group_archive", group, f"{group}: {msg}")
    messages.success(request, msg)
    return redirect("panel:group_detail", pk=group.pk)


@admin_required
@require_POST
def group_delete(request, pk):
    group = get_object_or_404(Group, pk=pk)
    try:
        name = str(group)
        group.delete()
        audit(request, "group_delete", None, f"Guruh o'chirildi: {name}")
        messages.success(request, f"\"{name}\" guruhi o'chirildi")
        return redirect("panel:groups")
    except ProtectedError:
        messages.error(request, "Bu guruhda o'quvchilar, davomat yoki to'lovlar mavjud — o'chirib bo'lmaydi. Guruhni arxivlashingiz mumkin.")
        return redirect("panel:group_detail", pk=group.pk)


# =============================== O'QUVCHILAR ===============================
@admin_required
def students(request):
    q = request.GET.get("q", "").strip()
    show = request.GET.get("show", "active")
    qs = User.objects.filter(role=User.Role.STUDENT).annotate(
        group_count=Count("enrollments", filter=Q(enrollments__status="active"), distinct=True),
        total_paid=Sum("payments__amount", filter=Q(payments__is_cancelled=False)),
    )
    if show == "active":
        qs = qs.filter(is_active=True)
    elif show == "inactive":
        qs = qs.filter(is_active=False)
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(login__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
    if show == "debtors":
        debts = debt_by_student()
        qs = qs.filter(pk__in=[k for k, v in debts.items() if v > 0])
    else:
        debts = debt_by_student()
    if request.GET.get("export") == "csv":
        all_students = list(qs.order_by("full_name"))
        for s in all_students:
            s.debt = debts.get(s.pk, 0)
        return exports.students_csv(all_students)
    page = paginate(request, qs.order_by("full_name"))
    for s in page:
        s.debt = debts.get(s.pk, 0)
    return render(request, "panel/students.html", {"page": page, "q": q, "show": show})


@admin_required
def student_edit(request, pk=None):
    obj = get_object_or_404(User, pk=pk, role=User.Role.STUDENT) if pk else None
    form = StudentForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        s = form.save()
        audit(request, "student_save", s, f"O'quvchi saqlandi: {s}")
        messages.success(request, "O'quvchi saqlandi")
        return redirect("panel:student_detail", pk=s.pk)
    back = reverse("panel:student_detail", args=[obj.pk]) if obj else reverse("panel:students")
    return render(request, "panel/form.html", {"form": form, "back": back,
                                               "title": "O'quvchini tahrirlash" if obj else "Yangi o'quvchi"})


@admin_required
def student_detail(request, pk):
    s = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    enroll_form = EnrollStudentForm(s, request.POST or None if "enroll_group" in request.POST else None)
    if request.method == "POST" and "enroll_group" in request.POST and enroll_form.is_valid():
        group = enroll_form.cleaned_data["group"]
        price = enroll_form.cleaned_data["monthly_price"]
        try:
            with transaction.atomic():
                e = Enrollment.objects.create(student=s, group=group, note="Admin tomonidan o'quvchi profilidan qo'shildi")
                e.transition(Enrollment.Status.ACTIVE, monthly_price=price)
            audit(request, "enroll_add", e, f"{s} → {group} guruhiga qo'shildi (narx {e.monthly_price})")
            messages.success(request, f"{s} {group} guruhiga muvaffaqiyatli qo'shildi")
            return redirect("panel:student_detail", pk=s.pk)
        except ValidationError as ex:
            messages.error(request, error_text(ex))

    balances = compute_balances(student=s)
    enrollments = s.enrollments.select_related("group__course").order_by("-created_at")
    for e in enrollments:
        e.rate = att.attendance_rate(Attendance.objects.filter(student=s, group=e.group))
    return render(request, "panel/student_detail.html", {
        "s": s, "balances": balances, "enrollments": enrollments,
        "total_debt": sum(b.debt for b in balances),
        "payments": s.payments.select_related("group", "received_by")[:30],
        "enroll_form": enroll_form,
    })


@admin_required
@require_POST
def student_toggle(request, pk):
    s = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    with transaction.atomic():
        if s.is_active:
            finished = 0
            for e in s.enrollments.filter(status=Enrollment.Status.ACTIVE).select_related("group"):
                e.transition(Enrollment.Status.FINISHED)
                finished += 1
            s.enrollments.filter(status=Enrollment.Status.PENDING).update(status=Enrollment.Status.REJECTED)
            s.is_active = False
            msg = f"{s} nofaol qilindi ({finished} ta guruhdan chiqarildi). Moliyaviy tarix saqlanadi."
        else:
            s.is_active = True
            msg = f"{s} qayta faollashtirildi"
        s.save(update_fields=["is_active"])
    audit(request, "student_toggle", s, msg)
    messages.success(request, msg)
    return redirect("panel:student_detail", pk=s.pk)


@admin_required
@require_POST
def student_delete(request, pk):
    s = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    try:
        name = str(s)
        s.delete()
        audit(request, "student_delete", None, f"O'quvchi o'chirildi: {name}")
        messages.success(request, f"\"{name}\" o'quvchisi o'chirildi")
        return redirect("panel:students")
    except ProtectedError:
        messages.error(request, "Bu o'quvchining a'zolik, davomat yoki to'lov tarixi mavjud — o'chirib bo'lmaydi. Uni nofaol qilishingiz mumkin.")
        return redirect("panel:student_detail", pk=pk)


@admin_required
def student_groups_json(request, pk):
    """To'lov formasi uchun: o'quvchining guruhlari, narxi va qarzi."""
    s = get_object_or_404(User, pk=pk, role=User.Role.STUDENT)
    balances = {b.group.pk: b for b in compute_balances(student=s)}
    data = []
    for e in (s.enrollments.filter(status__in=["active", "finished", "pending"])
              .select_related("group__course").order_by("status", "group__name")):
        if any(d["id"] == e.group_id for d in data):
            continue
        b = balances.get(e.group_id)
        data.append({
            "id": e.group_id, "label": f"{e.group.name} — {e.group.course.name} ({e.get_status_display()})",
            "price": e.monthly_price or e.group.course.monthly_price, "debt": b.debt if b else 0,
        })
    return JsonResponse({"groups": data})


# =============================== ARIZALAR ===============================
@admin_required
def enrollments(request):
    status = request.GET.get("status", "pending")
    qs = Enrollment.objects.select_related("student", "group__course")
    if status:
        qs = qs.filter(status=status)
    return render(request, "panel/enrollments.html", {
        "page": paginate(request, qs), "status": status, "statuses": Enrollment.Status.choices})


@admin_required
@require_POST
def enrollment_decide(request, pk, decision):
    # Faqat ikki amal: boshqa har qanday qiymat arizani "rad etib" yubormasligi kerak
    if decision not in ("approve", "reject"):
        raise Http404
    e = get_object_or_404(Enrollment.objects.select_related("student", "group__course"), pk=pk)
    back = safe_next(request, reverse("panel:enrollments"))
    try:
        with transaction.atomic():
            if decision == "approve":
                price = None
                if request.POST.get("monthly_price", "").strip():
                    form = ApproveEnrollmentForm(request.POST)
                    if not form.is_valid():
                        messages.error(request, "Oylik narx noto'g'ri kiritilgan (0 yoki undan katta butun son bo'lishi kerak)")
                        return redirect(back)
                    price = form.cleaned_data["monthly_price"]
                e.transition(Enrollment.Status.ACTIVE, monthly_price=price)
                msg = f"{e.student} {e.group} guruhiga qabul qilindi (oyiga {e.monthly_price:,} so'm)".replace(",", " ")
            else:
                e.transition(Enrollment.Status.REJECTED)
                msg = f"{e.student} arizasi rad etildi"
        audit(request, f"enroll_{decision}", e, msg)
        messages.success(request, msg)
    except ValidationError as ex:
        messages.error(request, error_text(ex))
    return redirect(back)


# =============================== TO'LOVLAR ===============================
def _filtered_payments(request):
    qs = Payment.objects.select_related("student", "group", "received_by", "cancelled_by")
    f = {
        "q": request.GET.get("q", "").strip(),
        "group": request.GET.get("group", "").strip(),
        "method": request.GET.get("method", ""),
        "state": request.GET.get("state", "valid"),
        "date_from": parse_date(request.GET.get("date_from")),
        "date_to": parse_date(request.GET.get("date_to")),
    }
    if f["q"]:
        qs = qs.filter(Q(student__full_name__icontains=f["q"]) | Q(student__phone__icontains=f["q"]))
    if int_param(f["group"]):
        qs = qs.filter(group_id=int_param(f["group"]))
    if f["method"]:
        qs = qs.filter(method=f["method"])
    if f["state"] == "valid":
        qs = qs.filter(is_cancelled=False)
    elif f["state"] == "cancelled":
        qs = qs.filter(is_cancelled=True)
    if f["date_from"]:
        qs = qs.filter(paid_on__gte=f["date_from"])
    if f["date_to"]:
        qs = qs.filter(paid_on__lte=f["date_to"])
    return qs, f


@admin_required
def payments(request):
    qs, f = _filtered_payments(request)
    if request.GET.get("export") == "csv":
        return exports.payments_csv(qs)
    total = qs.filter(is_cancelled=False).aggregate(s=Sum("amount"))["s"] or 0
    return render(request, "panel/payments.html", {
        "page": paginate(request, qs),
        "f": f,
        "total": total,
        "methods": Payment.Method.choices,
        "groups": Group.objects.select_related("course").all(),
    })


@admin_required
def payment_create(request):
    initial = {k: request.GET.get(k) for k in ("student", "group", "amount") if request.GET.get(k)}
    form = PaymentForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        p = form.save(commit=False)
        p.received_by = request.user
        p.save()
        audit(request, "payment_create", p, f"To'lov #{p.receipt_no}: {p.student}, {p.amount} so'm, {p.group}")
        messages.success(request, f"To'lov qabul qilindi. Kvitansiya #{p.receipt_no}")
        return redirect("panel:payment_receipt", pk=p.pk)
    return render(request, "panel/payment_form.html", {"form": form})


@admin_required
def payment_receipt(request, pk):
    p = get_object_or_404(Payment.objects.select_related("student", "group__course", "received_by"), pk=pk)
    return render(request, "panel/receipt.html", {"p": p})


@admin_required
def payment_cancel(request, pk):
    p = get_object_or_404(Payment.objects.select_related("student", "group"), pk=pk, is_cancelled=False)
    form = CancelPaymentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        p.is_cancelled = True
        p.cancelled_at = timezone.now()
        p.cancelled_by = request.user
        p.cancel_reason = form.cleaned_data["reason"]
        p.save()
        audit(request, "payment_cancel", p, f"To'lov #{p.receipt_no} bekor qilindi ({p.amount} so'm): {p.cancel_reason}")
        messages.success(request, f"To'lov #{p.receipt_no} bekor qilindi")
        return redirect("panel:payments")
    return render(request, "panel/payment_cancel.html", {"p": p, "form": form})


# =============================== QARZDORLAR ===============================
@admin_required
def debts(request):
    group_id = request.GET.get("group", "")
    rows = [b for b in compute_balances() if b.debt > 0]
    if group_id:
        rows = [b for b in rows if str(b.group.pk) == group_id]
    rows.sort(key=lambda b: -b.debt)
    if request.GET.get("export") == "csv":
        return exports.debts_csv(rows)
    return render(request, "panel/debts.html", {
        "rows": rows, "total": sum(b.debt for b in rows), "debtors": len({b.student.pk for b in rows}),
        "groups": Group.objects.all(), "group_id": group_id})


# =============================== DAVOMAT ===============================
@admin_required
def attendance(request):
    return attendance_sheet(request, Group.objects.filter(is_archived=False).select_related("course"),
                            "panel:attendance", "panel/attendance.html")


# =============================== AUDIT ===============================
@admin_required
def audit_log(request):
    qs = AuditLog.objects.select_related("actor")
    action = request.GET.get("action", "")
    q = request.GET.get("q", "").strip()
    date_from = parse_date(request.GET.get("date_from"))
    date_to = parse_date(request.GET.get("date_to"))
    if action:
        qs = qs.filter(action=action)
    if q:
        qs = qs.filter(Q(description__icontains=q) | Q(actor__full_name__icontains=q) | Q(actor__login__icontains=q) | Q(ip__icontains=q))
    if date_from:
        qs = qs.filter(created_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(created_at__date__lte=date_to)
    actions = AuditLog.objects.values_list("action", flat=True).distinct().order_by("action")
    return render(request, "panel/audit.html", {
        "page": paginate(request, qs, 50),
        "action": action,
        "actions": actions,
        "q": q,
        "date_from": date_from,
        "date_to": date_to,
    })


# =============================== VIDEO DARSLAR ===============================
@admin_required
def lessons(request):
    qs = (VideoLesson.objects.select_related("subject", "course")
          .annotate(done_count=Count("student_progress", filter=Q(student_progress__is_completed=True)),
                    review_count=Count("student_progress", filter=Q(student_progress__needs_review=True)))
          .order_by("subject__name", "order", "id"))
    subject_id = int_param(request.GET.get("subject"))
    if subject_id:
        qs = qs.filter(subject_id=subject_id)
    return render(request, "panel/lessons.html", {
        "lessons": qs, "subjects": Subject.objects.all(), "subject_id": str(subject_id or "")})


@admin_required
def lesson_edit(request, pk=None):
    obj = get_object_or_404(VideoLesson, pk=pk) if pk else None
    form = VideoLessonForm(request.POST or None, instance=obj,
                           initial={"subject": int_param(request.GET.get("subject"))})
    return _form_page(request, form, title="Video darsni tahrirlash" if obj else "Yangi video dars",
                      back=reverse("panel:lessons"), success="Video dars saqlandi", action="lesson_save",
                      description=lambda o: f"Video dars saqlandi: {o}")


@admin_required
@require_POST
def lesson_delete(request, pk):
    obj = get_object_or_404(VideoLesson, pk=pk)
    name = str(obj)
    obj.delete()
    audit(request, "lesson_delete", None, f"Video dars o'chirildi: {name}")
    messages.success(request, f"\"{obj.title}\" darsi o'chirildi")
    return redirect("panel:lessons")
