from datetime import date, timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from center.models import Attendance, AuditLog, Course, Enrollment, Group, Payment, Subject, VideoLesson

from .factories import enroll, make_admin, make_group, make_student, make_teacher, pay


class AdminFlowTests(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.client.force_login(self.admin)
        self.student = make_student()
        self.group = make_group(start=date(2026, 1, 10))

    def test_all_admin_pages_render(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        p = pay(self.student, self.group, 100_000)
        for name, args in [("panel:dashboard", []), ("panel:subjects", []), ("panel:courses", []),
                           ("panel:teachers", []), ("panel:groups", []), ("panel:group_detail", [self.group.pk]),
                           ("panel:students", []), ("panel:student_detail", [self.student.pk]),
                           ("panel:enrollments", []), ("panel:payments", []), ("panel:payment_create", []),
                           ("panel:payment_receipt", [p.pk]), ("panel:payment_cancel", [p.pk]),
                           ("panel:debts", []), ("panel:attendance", []), ("panel:audit", []),
                           ("panel:subject_create", []), ("panel:course_create", []), ("panel:teacher_create", []),
                           ("panel:group_create", []), ("panel:student_create", []), ("accounts:profile", [])]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)

    def test_csv_exports(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        pay(self.student, self.group, 100_000)
        r = self.client.get(reverse("panel:payments") + "?export=csv")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Ali Valiyev", r.content.decode("utf-8-sig"))
        r = self.client.get(reverse("panel:debts") + "?export=csv")
        self.assertIn("Ali Valiyev", r.content.decode("utf-8-sig"))

    def test_payment_is_cancelled_not_deleted(self):
        """Eski xato: to'lov izsiz o'chirilardi."""
        enroll(self.student, self.group, on=date(2026, 1, 10))
        p = pay(self.student, self.group, 100_000)
        r = self.client.post(reverse("panel:payment_cancel", args=[p.pk]), {"reason": "Xato kiritilgan"})
        self.assertEqual(r.status_code, 302)
        p.refresh_from_db()
        self.assertTrue(p.is_cancelled)
        self.assertEqual(p.cancelled_by, self.admin)
        self.assertTrue(AuditLog.objects.filter(action="payment_cancel").exists())

    def test_payment_requires_membership_and_past_date(self):
        """Eski xato: to'lovni istalgan foydalanuvchi/guruhga yozish mumkin edi."""
        teacher = make_teacher()
        url = reverse("panel:payment_create")
        r = self.client.post(url, {"student": self.student.pk, "group": self.group.pk, "amount": 1000,
                                   "method": "cash", "paid_on": "2026-01-10"})
        self.assertContains(r, "ushbu guruhga a&#x27;zo emas")
        r = self.client.post(url, {"student": teacher.pk, "group": self.group.pk, "amount": 1000,
                                   "method": "cash", "paid_on": "2026-01-10"})
        self.assertEqual(r.status_code, 200)
        enroll(self.student, self.group, on=date(2026, 1, 10))
        future = (timezone.localdate() + timedelta(days=3)).isoformat()
        r = self.client.post(url, {"student": self.student.pk, "group": self.group.pk, "amount": 1000,
                                   "method": "cash", "paid_on": future})
        self.assertContains(r, "kelajakda")
        self.assertEqual(Payment.objects.count(), 0)
        r = self.client.post(url, {"student": self.student.pk, "group": self.group.pk, "amount": 1000,
                                   "method": "cash", "paid_on": "2026-01-10"})
        p = Payment.objects.get()
        self.assertRedirects(r, reverse("panel:payment_receipt", args=[p.pk]))
        self.assertEqual(p.received_by, self.admin)

    def test_deactivating_student_keeps_history(self):
        """Eski xato: o'quvchi o'chirilganda to'lovlari ham o'chardi."""
        enroll(self.student, self.group, on=date(2026, 1, 10))
        pay(self.student, self.group, 100_000)
        self.client.post(reverse("panel:student_toggle", args=[self.student.pk]))
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)
        self.assertEqual(Payment.objects.filter(student=self.student).count(), 1)
        self.assertFalse(Enrollment.objects.filter(student=self.student, status="active").exists())

    def test_approve_with_discount(self):
        e = Enrollment.objects.create(student=self.student, group=self.group)
        self.client.post(reverse("panel:enrollment_decide", args=[e.pk, "approve"]), {"monthly_price": 250000})
        e.refresh_from_db()
        self.assertEqual((e.status, e.monthly_price), ("active", 250000))

    def test_subject_in_use_cannot_be_deleted(self):
        subject = self.group.course.subject
        self.client.post(reverse("panel:subject_delete", args=[subject.pk]))
        self.assertTrue(Subject.objects.filter(pk=subject.pk).exists())

    def test_subject_with_video_lessons_cannot_be_deleted(self):
        """Xato: kurssiz, lekin video darsli fan o'chirilganda darslar va progress jimgina o'chib ketardi."""
        subject = Subject.objects.create(name="Test fani (video)")
        VideoLesson.objects.create(subject=subject, title="1-dars", video_url="https://youtu.be/abcdefghijk")
        self.client.post(reverse("panel:subject_delete", args=[subject.pk]))
        self.assertTrue(Subject.objects.filter(pk=subject.pk).exists())
        self.assertEqual(VideoLesson.objects.filter(subject=subject).count(), 1)

    def test_unknown_enrollment_decision_is_404(self):
        """Xato: /enrollments/<id>/<istalgan-so'z>/ arizani rad etib yuborardi."""
        e = Enrollment.objects.create(student=self.student, group=self.group)
        r = self.client.post(reverse("panel:enrollment_decide", args=[e.pk, "bogus"]))
        self.assertEqual(r.status_code, 404)
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")

    def test_invalid_approve_price_is_reported(self):
        """Xato: noto'g'ri narx kiritilsa, jimgina to'liq kurs narxi bilan qabul qilinardi."""
        e = Enrollment.objects.create(student=self.student, group=self.group)
        self.client.post(reverse("panel:enrollment_decide", args=[e.pk, "approve"]), {"monthly_price": "-5"})
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")
        self.client.post(reverse("panel:enrollment_decide", args=[e.pk, "approve"]), {"monthly_price": ""})
        e.refresh_from_db()
        self.assertEqual((e.status, e.monthly_price), ("active", self.group.course.monthly_price))

    def test_payment_from_inactive_student_with_debt(self):
        """Xato: nofaol qilingan o'quvchining eski qarzi uchun to'lov qabul qilib bo'lmasdi."""
        enroll(self.student, self.group, on=date(2026, 1, 10))
        self.client.post(reverse("panel:student_toggle", args=[self.student.pk]))
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)
        r = self.client.post(reverse("panel:payment_create"), {
            "student": self.student.pk, "group": self.group.pk, "amount": 1000, "method": "cash",
            "paid_on": "2026-01-10"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Payment.objects.filter(student=self.student).count(), 1)

    def test_csv_export_neutralizes_formulas(self):
        """CSV injection: o'quvchi ismi "=" bilan boshlansa, Excel uni formula sifatida bajarmasin."""
        self.student.full_name = '=HYPERLINK("http://example.com")'
        self.student.save()
        body = self.client.get(reverse("panel:students") + "?export=csv&show=all").content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", body)

    def test_teacher_with_groups_cannot_be_deactivated(self):
        t = make_teacher()
        self.group.teacher = t
        self.group.save()
        self.client.post(reverse("panel:teacher_toggle", args=[t.pk]))
        t.refresh_from_db()
        self.assertTrue(t.is_active)

    def test_create_teacher_and_group_subject_check(self):
        math = Subject.objects.create(name="Matematika (test)")
        r = self.client.post(reverse("panel:teacher_create"), {
            "full_name": "Olim Rahimov", "login": "Olim.Rahimov", "phone": "90 123 45 67", "email": "Olim@Test.uz",
            "password1": "Ustoz-Parol-2026", "password2": "Ustoz-Parol-2026", "subjects": [math.pk]})
        self.assertEqual(r.status_code, 302)
        t = User.objects.get(login="olim.rahimov")
        self.assertEqual((t.role, t.phone, t.must_change_password), ("teacher", "+998901234567", True))
        # Matematika o'qituvchisini ingliz tili guruhiga biriktirib bo'lmaydi
        r = self.client.post(reverse("panel:group_edit", args=[self.group.pk]), {
            "name": self.group.name, "course": self.group.course.pk, "teacher": t.pk,
            "start_date": "2026-01-10", "capacity": 15})
        self.assertContains(r, "fanidan dars bermaydi")

    def test_course_delete(self):
        c = Course.objects.create(name="Temp Course", subject=self.group.course.subject, monthly_price=100000)
        r = self.client.post(reverse("panel:course_delete", args=[c.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Course.objects.filter(pk=c.pk).exists())
        # Kursga guruh bog'langan bo'lsa o'chirilmaydi
        r = self.client.post(reverse("panel:course_delete", args=[self.group.course.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Course.objects.filter(pk=self.group.course.pk).exists())

    def test_teacher_delete(self):
        t = make_teacher(login="temp_teacher")
        r = self.client.post(reverse("panel:teacher_delete", args=[t.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(User.objects.filter(pk=t.pk).exists())
        # Guruh biriktirilgan o'qituvchi o'chirilmaydi
        self.group.teacher = make_teacher(login="busy_t")
        self.group.save()
        r = self.client.post(reverse("panel:teacher_delete", args=[self.group.teacher.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.group.teacher.pk).exists())

    def test_group_delete(self):
        empty_g = make_group(name="EMPTY-01")
        r = self.client.post(reverse("panel:group_delete", args=[empty_g.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Group.objects.filter(pk=empty_g.pk).exists())
        # O'quvchisi bor guruh o'chirilmaydi
        enroll(self.student, self.group, on=date(2026, 1, 10))
        r = self.client.post(reverse("panel:group_delete", args=[self.group.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Group.objects.filter(pk=self.group.pk).exists())

    def test_student_delete(self):
        temp_s = make_student(login="temp_s", name="Temp Student")
        r = self.client.post(reverse("panel:student_delete", args=[temp_s.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(User.objects.filter(pk=temp_s.pk).exists())
        # Tarixi bor o'quvchi o'chirilmaydi
        enroll(self.student, self.group, on=date(2026, 1, 10))
        r = self.client.post(reverse("panel:student_delete", args=[self.student.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.student.pk).exists())

    def test_student_csv_export(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        r = self.client.get(reverse("panel:students") + "?export=csv")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Ali Valiyev", r.content.decode("utf-8-sig"))

    def test_student_enroll_from_detail(self):
        g2 = make_group(name="G2-NEW")
        r = self.client.post(reverse("panel:student_detail", args=[self.student.pk]),
                             {"enroll_group": "1", "group": g2.pk, "monthly_price": 200000})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Enrollment.objects.filter(student=self.student, group=g2, status="active").exists())

    def test_payments_group_filter(self):
        g2 = make_group(name="G2-FILTER")
        enroll(self.student, self.group, on=date(2026, 1, 10))
        enroll(self.student, g2, on=date(2026, 1, 10))
        p1 = pay(self.student, self.group, 50_000)
        p2 = pay(self.student, g2, 80_000)
        r = self.client.get(reverse("panel:payments") + f"?group={self.group.pk}")
        self.assertContains(r, p1.receipt_no)
        self.assertNotContains(r, p2.receipt_no)

    def test_audit_filters(self):
        AuditLog.objects.create(actor=self.admin, action="custom_act", description="Noyob tavsif 12345")
        r = self.client.get(reverse("panel:audit") + "?q=12345")
        self.assertContains(r, "Noyob tavsif 12345")
        r = self.client.get(reverse("panel:audit") + "?q=notfoundstring")
        self.assertNotContains(r, "Noyob tavsif 12345")


class AttendanceTests(TestCase):
    def setUp(self):
        self.teacher = make_teacher()
        self.group = make_group(teacher=self.teacher, start=timezone.localdate() - timedelta(days=60))
        self.s1 = make_student("anvar", "Anvar")
        self.s2 = make_student("bobur", "Bobur")
        enroll(self.s1, self.group, on=self.group.start_date)
        enroll(self.s2, self.group, on=self.group.start_date)
        self.client.force_login(self.teacher)
        self.url = reverse("teacher:attendance")

    def post(self, day, statuses):
        data = {"group": self.group.pk, "date": day.isoformat()}
        data.update({f"status_{k.pk}": v for k, v in statuses.items()})
        return self.client.post(self.url, data)

    def test_every_student_must_be_marked(self):
        """Eski xato: hamma oldindan 'keldi' edi va tekshirmasdan saqlanardi."""
        today = timezone.localdate()
        r = self.post(today, {self.s1: "present"})
        self.assertContains(r, "holat tanlanmagan")
        self.assertEqual(Attendance.objects.count(), 0)
        self.post(today, {self.s1: "present", self.s2: "absent"})
        self.assertEqual(Attendance.objects.count(), 2)

    @override_settings(ATTENDANCE_EDIT_DAYS=3)
    def test_teacher_edit_window_and_future(self):
        old = timezone.localdate() - timedelta(days=10)
        self.post(old, {self.s1: "present", self.s2: "present"})
        self.assertEqual(Attendance.objects.count(), 0)
        self.post(timezone.localdate() + timedelta(days=1), {self.s1: "present", self.s2: "present"})
        self.assertEqual(Attendance.objects.count(), 0)

    def test_teacher_cannot_access_other_group(self):
        other = make_group(name="OTHER")
        self.assertEqual(self.client.get(self.url + f"?group={other.pk}").status_code, 404)
        self.assertEqual(self.client.get(reverse("teacher:group_detail", args=[other.pk])).status_code, 404)

    def test_teacher_pages_render(self):
        for url in [reverse("teacher:dashboard"), reverse("teacher:group_detail", args=[self.group.pk]), self.url]:
            self.assertEqual(self.client.get(url).status_code, 200)


class StudentFlowTests(TestCase):
    def setUp(self):
        self.student = make_student()
        self.group = make_group(start=date(2026, 1, 10), capacity=1)
        self.client.force_login(self.student)

    def test_pages_render(self):
        for name in ["student:dashboard", "student:courses", "student:payments", "student:attendance", "accounts:profile"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_apply_once(self):
        url = reverse("student:apply", args=[self.group.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(Enrollment.objects.filter(student=self.student).count(), 1)

    def test_cannot_apply_to_full_group(self):
        enroll(make_student("xasan", "X"), self.group, on=date(2026, 1, 10))
        self.client.post(reverse("student:apply", args=[self.group.pk]))
        self.assertFalse(Enrollment.objects.filter(student=self.student).exists())

    def test_debt_warning_shown(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        self.assertContains(self.client.get(reverse("student:dashboard")), "qarzdorlik bor")

    def test_student_payment_receipt(self):
        enroll(self.student, self.group, on=date(2026, 1, 10))
        p = pay(self.student, self.group, 100_000)
        r = self.client.get(reverse("student:payment_receipt", args=[p.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, p.receipt_no)
        # O'quvchiga admin paneliga olib boruvchi (403 beradigan) havolalar ko'rsatilmaydi
        self.assertNotContains(r, "/panel/")
        # Boshqa o'quvchining kvitansiyasini ko'ra olmaydi
        other_group = make_group(name="OTHER-G", capacity=10)
        other_s = make_student(login="other_s")
        enroll(other_s, other_group, on=date(2026, 1, 10))
        p_other = pay(other_s, other_group, 50_000)
        self.assertEqual(self.client.get(reverse("student:payment_receipt", args=[p_other.pk])).status_code, 404)

    def test_student_application_cancel(self):
        self.client.post(reverse("student:apply", args=[self.group.pk]))
        e = Enrollment.objects.get(student=self.student, group=self.group, status="pending")
        r = self.client.post(reverse("student:application_cancel", args=[e.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Enrollment.objects.filter(pk=e.pk).exists())

    def test_home_page_anonymous_catalog(self):
        self.client.logout()
        r = self.client.get(reverse("home"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Kurslar va ochiq guruhlar")
        self.assertContains(r, self.group.course.name)
        self.assertContains(r, "Kursga yozilish")

    def test_home_page_student_view_and_apply(self):
        r = self.client.get(reverse("home"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Ariza topshirish")
        r_apply = self.client.post(reverse("student:apply", args=[self.group.pk]), {"next": reverse("home")})
        self.assertRedirects(r_apply, reverse("home"))
        r2 = self.client.get(reverse("home"))
        self.assertContains(r2, "Ariza topshirilgan")

    def test_home_page_search_and_filter(self):
        r_search = self.client.get(reverse("home") + f"?q={self.group.course.name}")
        self.assertEqual(r_search.status_code, 200)
        self.assertContains(r_search, self.group.name)

        r_sub = self.client.get(reverse("home") + f"?subject={self.group.course.subject_id}")
        self.assertEqual(r_sub.status_code, 200)
        self.assertContains(r_sub, self.group.course.name)

    def test_home_hero_lead_prefills_registration(self):
        self.client.logout()
        r = self.client.get(reverse("accounts:register") + "?full_name=Jamshid+Toshmatov&phone=901234567")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'value="Jamshid Toshmatov"')
        self.assertContains(r, 'value="jamshid_toshmatov"')
        self.assertContains(r, 'value="901234567"')
