from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase

from center.models import Enrollment
from center.services.billing import add_months, compute_balances, periods_started

from .factories import enroll, make_group, make_student, pay


class PeriodTests(TestCase):
    def test_periods(self):
        s = date(2026, 11, 20)
        self.assertEqual(periods_started(s, date(2026, 11, 19)), 0)
        self.assertEqual(periods_started(s, date(2026, 11, 20)), 1)
        self.assertEqual(periods_started(s, date(2026, 12, 19)), 1)
        self.assertEqual(periods_started(s, date(2026, 12, 20)), 2)

    def test_month_end_clamping(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        # 31-yanvardan boshlansa, 28-fevralda 2-oy boshlanadi
        self.assertEqual(periods_started(date(2026, 1, 31), date(2026, 2, 28)), 2)
        self.assertEqual(periods_started(date(2026, 1, 31), date(2027, 2, 28)), 14)


class BalanceTests(TestCase):
    def setUp(self):
        self.student = make_student()
        self.group = make_group(price=400_000, duration=6, start=date(2026, 1, 10))

    def balance(self, today):
        (b,) = compute_balances(student=self.student, today=today)
        return b

    def test_basic_debt_and_partial_payment(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        pay(self.student, self.group, 150_000)
        b = self.balance(date(2026, 2, 15))  # 2 oy boshlangan
        self.assertEqual((b.months, b.due, b.paid, b.debt), (2, 800_000, 150_000, 650_000))

    def test_duration_cap(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        self.assertEqual(self.balance(date(2027, 6, 1)).months, 6)

    def test_rejoin_keeps_old_debt(self):
        """Eski xato: qayta qo'shilganda eski qarz yo'qolardi."""
        e = enroll(self.student, self.group, on=date(2026, 1, 10))
        e.transition(Enrollment.Status.FINISHED, on_date=date(2026, 3, 1))  # yanvar + fevral = 2 oy
        enroll(self.student, self.group, on=date(2026, 5, 10))               # yangi davr
        b = self.balance(date(2026, 5, 20))                                   # +1 oy
        self.assertEqual(b.months, 3)
        self.assertEqual(b.debt, 1_200_000)

    def test_price_change_not_retroactive(self):
        """Eski xato: kurs narxi o'zgarsa, o'tgan oylar qayta hisoblanardi."""
        enroll(self.student, self.group, on=date(2026, 1, 10))
        self.group.course.monthly_price = 900_000
        self.group.course.save()
        self.assertEqual(self.balance(date(2026, 1, 20)).due, 400_000)

    def test_discount_price(self):
        enroll(self.student, self.group, on=date(2026, 1, 10), price=300_000)
        self.assertEqual(self.balance(date(2026, 1, 20)).due, 300_000)

    def test_finished_same_day_has_no_debt(self):
        e = enroll(self.student, self.group, on=date(2026, 2, 1))
        e.transition(Enrollment.Status.FINISHED, on_date=date(2026, 2, 1))
        self.assertEqual(self.balance(date(2026, 4, 1)).due, 0)

    def test_cancelled_payment_ignored(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        pay(self.student, self.group, 400_000, is_cancelled=True)
        self.assertEqual(self.balance(date(2026, 1, 20)).debt, 400_000)

    def test_overpayment_shows_credit(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        pay(self.student, self.group, 1_000_000)
        b = self.balance(date(2026, 1, 20))
        self.assertEqual((b.debt, b.credit), (0, 600_000))

    def test_cannot_reject_active_enrollment(self):
        """Eski xato: faol a'zolikni 'rad etish' qarzni yo'qotardi."""
        e = enroll(self.student, self.group, on=date(2026, 1, 10))
        with self.assertRaises(ValidationError):
            e.transition(Enrollment.Status.REJECTED)

    def test_capacity_enforced(self):
        g = make_group(name="SMALL", capacity=1)
        enroll(self.student, g, on=date(2026, 1, 10))
        with self.assertRaises(ValidationError):
            enroll(make_student("b@test.uz", "Bek"), g, on=date(2026, 1, 10))
