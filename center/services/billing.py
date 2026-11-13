"""
Qarzdorlik hisobi.

Qoidalar:
  * Har bir a'zolik davri uchun hisob guruh boshlangan sana yoki o'quvchi qabul qilingan
    sanadan (qaysi biri keyin bo'lsa) boshlanadi.
  * Har oyning shu kunida navbatdagi oylik to'lov muddati keladi. Oyda bunday kun bo'lmasa
    (masalan, 31-yanvardan boshlangan bo'lsa), oyning oxirgi kuni olinadi.
  * Faol a'zolik uchun bugungi kun hisobga kiradi. Tugagan a'zolik uchun chiqqan kun
    kirmaydi: shu kuni yangi oy boshlansa, u hisoblanmaydi (adashib qo'shilib, shu kuni
    chiqarilgan o'quvchi uchun qarz paydo bo'lmaydi).
  * Narx — a'zolik faollashgan paytda nusxalangan narx (chegirma bo'lishi mumkin).
  * Bitta guruh bo'yicha jami oylar kurs davomiyligidan oshmaydi (qayta qo'shilganda ham).
  * Bekor qilingan to'lovlar hisobga olinmaydi.
"""
from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Sum
from django.utils import timezone

from accounts.models import User
from center.models import Enrollment, Group, Payment


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def periods_started(start: date | None, end_inclusive: date) -> int:
    """start dan end_inclusive gacha (ikkalasi ham kiradi) boshlangan oylik davrlar soni."""
    if start is None or end_inclusive < start:
        return 0
    n = (end_inclusive.year - start.year) * 12 + (end_inclusive.month - start.month)
    return n + 1 if add_months(start, n) <= end_inclusive else n


@dataclass
class Balance:
    student: User
    group: Group
    months: int = 0
    due: int = 0
    paid: int = 0
    is_active: bool = False

    @property
    def debt(self) -> int:
        return max(0, self.due - self.paid)

    @property
    def credit(self) -> int:
        """Ortiqcha to'langan summa (oldindan to'lov)."""
        return max(0, self.paid - self.due)


def compute_balances(*, student=None, group=None, today: date | None = None) -> list[Balance]:
    today = today or timezone.localdate()
    enrollments = (
        Enrollment.objects.filter(status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.FINISHED],
                                  activated_on__isnull=False)
        .select_related("student", "group__course")
        .order_by("activated_on", "id")
    )
    payments = Payment.objects.filter(is_cancelled=False)
    if student is not None:
        enrollments = enrollments.filter(student=student)
        payments = payments.filter(student=student)
    if group is not None:
        enrollments = enrollments.filter(group=group)
        payments = payments.filter(group=group)

    balances: dict[tuple[int, int], Balance] = {}
    for e in enrollments:
        key = (e.student_id, e.group_id)
        b = balances.setdefault(key, Balance(student=e.student, group=e.group))
        start = max(d for d in (e.group.start_date, e.activated_on) if d)
        if e.status == Enrollment.Status.ACTIVE:
            end = today
            b.is_active = True
        else:
            end = (e.ended_on or today) - timedelta(days=1)
        months = periods_started(start, end)
        months = max(0, min(months, e.group.course.duration_months - b.months))
        b.months += months
        b.due += months * (e.monthly_price or 0)

    paid = {(p["student_id"], p["group_id"]): p["total"]
            for p in payments.values("student_id", "group_id").annotate(total=Sum("amount"))}

    # Hisobi yo'q, lekin to'lovi bor juftliklar (masalan, guruh boshlanishidan oldin oldindan to'lov)
    missing = [k for k in paid if k not in balances]
    if missing:
        users = User.objects.in_bulk({k[0] for k in missing})
        groups = Group.objects.select_related("course").in_bulk({k[1] for k in missing})
        for k in missing:
            balances[k] = Balance(student=users[k[0]], group=groups[k[1]])

    for key, b in balances.items():
        b.paid = paid.get(key, 0)
    return sorted(balances.values(), key=lambda b: (b.student.full_name, b.group.name))


def debt_by_student(today: date | None = None) -> dict[int, int]:
    result: dict[int, int] = defaultdict(int)
    for b in compute_balances(today=today):
        result[b.student.pk] += b.debt
    return result
