"""Testlar uchun ma'lumot yaratish yordamchilari."""
from datetime import date

from accounts.models import User
from center.models import Course, Enrollment, Group, Payment, Subject, TeacherProfile

PASSWORD = "Xavfsiz-Parol-2026"


def make_admin(email="admin@test.uz", **kw):
    return User.objects.create_superuser(email=email, password=PASSWORD, full_name="Admin", **kw)


def make_teacher(email="teacher@test.uz", subjects=()):
    u = User.objects.create_user(email=email, password=PASSWORD, full_name="Aziz Karimov", role=User.Role.TEACHER)
    p = TeacherProfile.objects.create(user=u)
    p.subjects.set(subjects)
    return u


def make_student(email="ali@test.uz", name="Ali Valiyev"):
    return User.objects.create_user(email=email, password=PASSWORD, full_name=name, phone="+998901234567")


def make_group(name="ENG-01", price=400_000, duration=6, start=date(2026, 1, 10), teacher=None, capacity=15):
    subject = Subject.objects.get_or_create(name="Ingliz tili")[0]
    course = Course.objects.create(name=f"English {name}", subject=subject, monthly_price=price, duration_months=duration)
    return Group.objects.create(name=name, course=course, start_date=start, teacher=teacher, capacity=capacity)


def enroll(student, group, on, price=None):
    e = Enrollment.objects.create(student=student, group=group)
    e.transition(Enrollment.Status.ACTIVE, monthly_price=price, on_date=on)
    return e


def pay(student, group, amount, on=date(2026, 1, 10), **kw):
    return Payment.objects.create(student=student, group=group, amount=amount, paid_on=on, **kw)
