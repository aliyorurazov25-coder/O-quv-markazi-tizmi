"""Har bir sahifani har bir rol bilan ochib chiqadi: hech biri 500 xato bermasligi kerak."""
from datetime import date

from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from center.models import Enrollment, Payment, VideoLesson

from .factories import enroll, make_admin, make_group, make_student, make_teacher, pay

SKIP = ("admin:",)  # Django'ning o'z admin paneli


def iter_patterns(resolver, ns=""):
    for p in resolver.url_patterns:
        if isinstance(p, URLResolver):
            yield from iter_patterns(p, f"{ns}{p.namespace}:" if p.namespace else ns)
        elif isinstance(p, URLPattern) and p.name:
            yield f"{ns}{p.name}", list(p.pattern.converters)


class SmokeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_admin()
        cls.teacher = make_teacher()
        cls.student = make_student()
        cls.group = make_group(teacher=cls.teacher)
        cls.enrollment = enroll(cls.student, cls.group, on=date(2026, 1, 10))
        cls.payment = pay(cls.student, cls.group, 100_000, received_by=cls.admin)
        cls.lesson = VideoLesson.objects.create(subject=cls.group.course.subject, title="Dars",
                                                video_url="https://youtu.be/dQw4w9WgXcQ")

    def kwargs_for(self, name, params):
        ids = {"group_id": self.group.pk}
        pk_by_prefix = {"group": self.group.pk, "student": self.student.pk, "teacher": self.teacher.pk,
                        "course": self.group.course.pk, "subject": self.group.course.subject.pk,
                        "payment": self.payment.pk, "receipt": self.payment.pk, "enrollment": self.enrollment.pk,
                        "lesson": self.lesson.pk, "application": self.enrollment.pk}
        out = {}
        for p in params:
            if p in ids:
                out[p] = ids[p]
            else:
                short = name.split(":")[-1]
                out[p] = next((v for k, v in pk_by_prefix.items() if short.startswith(k)), self.payment.pk)
        return out

    def test_no_page_returns_500(self):
        users = {"anon": None, "admin": self.admin, "teacher": self.teacher, "student": self.student}
        checked = 0
        self.codes = {}
        self.ok_by_role = {}
        for role, user in users.items():
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            for name, params in iter_patterns(get_resolver()):
                if name.startswith(SKIP) or name in ("accounts:logout",):
                    continue
                url = reverse(name, kwargs=self.kwargs_for(name, params))
                for query in ({}, {"subject": "x", "group": "x", "teacher": "x", "page": "x", "date": "x", "q": "'"}):
                    r = self.client.get(url, query)
                    self.assertLess(r.status_code, 500, f"{role} GET {url} {query} -> {r.status_code}")
                    checked += 1
                    self.codes[r.status_code] = self.codes.get(r.status_code, 0) + 1
                    if r.status_code == 200:
                        self.ok_by_role[role] = self.ok_by_role.get(role, 0) + 1
        self.assertGreater(checked, 100)
        # Har bir rol uchun sahifalar haqiqatan ochilgan bo'lishi kerak (faqat redirect/403 emas)
        for role in ("admin", "teacher", "student"):
            self.assertGreater(self.ok_by_role.get(role, 0), 5, f"{role}: sahifalar ochilmadi {self.codes}")
