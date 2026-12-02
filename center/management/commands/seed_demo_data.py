import random
from datetime import date, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from center.models import Attendance, Course, Enrollment, Group, Payment, Subject, TeacherProfile


class Command(BaseCommand):
    help = "Tizimni to'liq sinab ko'rish uchun namunaviy (demo) ma'lumotlarni yaratadi."

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Avval demo ma'lumotlarni tozalash (faqat DEBUG=1)")
        parser.add_argument("--force", action="store_true",
                            help="DEBUG=0 bo'lsa ham demo ma'lumot qo'shish (ishchi bazaga soxta foydalanuvchilar qo'shiladi!)")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("Bu buyruq sinov uchun: zaif parolli (teacher123/student123) demo foydalanuvchilar "
                               "yaratadi. DEBUG=1 qiling yoki ongli ravishda --force qo'shing.")
        if options["clear"] and not settings.DEBUG:
            raise CommandError("--clear BARCHA to'lov, davomat va foydalanuvchilarni o'chiradi. "
                               "Faqat DEBUG=1 (sinov muhiti) da ruxsat etiladi.")
        if options["clear"]:
            self.stdout.write("Eski ma'lumotlar tozalanmoqda...")
            Attendance.objects.all().delete()
            Payment.objects.all().delete()
            Enrollment.objects.all().delete()
            Group.objects.all().delete()
            Course.objects.all().delete()
            # TeacherProfile.user — PROTECT, shuning uchun profillar foydalanuvchilardan oldin o'chiriladi
            TeacherProfile.objects.all().delete()
            User.objects.filter(role__in=[User.Role.TEACHER, User.Role.STUDENT]).delete()

        today = timezone.localdate()

        # 1. Fanlarni topish yoki yaratish
        math, _ = Subject.objects.get_or_create(name="Matematika")
        english, _ = Subject.objects.get_or_create(name="Ingliz tili")
        python_subj, _ = Subject.objects.get_or_create(name="Dasturlash")
        physics, _ = Subject.objects.get_or_create(name="Fizika")

        # 2. Kurslar
        courses_data = [
            ("General English (Pre-IELTS)", english, 350_000, 4, "Boshlang'ich va o'rta darajadagi o'quvchilar uchun"),
            ("IELTS Intensive", english, 450_000, 3, "IELTS 7.0+ ball olishga tayyorgarlik kursi"),
            ("Mental arifmetika", math, 300_000, 6, "Bolalar uchun tezkor hisoblash texnikasi"),
            ("Milliy sertifikat (Matematika)", math, 400_000, 4, "Abituriyentlar va sertifikat oluvchilar uchun"),
            ("Python asoslari va Django", python_subj, 500_000, 5, "Noldan backend dasturlash kursi"),
            ("Frontend (HTML, CSS, JavaScript)", python_subj, 450_000, 4, "Veb-saytlar yaratish kursi"),
            ("Fizika — Abituriyent", physics, 350_000, 6, "OTM larga kirish imtihonlariga tayyorgarlik"),
        ]
        created_courses = []
        for name, subj, price, duration, desc in courses_data:
            c, _ = Course.objects.get_or_create(
                name=name, subject=subj,
                defaults={"monthly_price": price, "duration_months": duration, "description": desc, "is_active": True}
            )
            created_courses.append(c)

        # 3. O'qituvchilar
        teachers_data = [
            ("Aziz Karimov", "aziz_ustoz", "+998901112233", "aziz@markaz.uz", [english]),
            ("Dilnoza Rahimova", "dilnoza_ustoz", "+998902223344", "dilnoza@markaz.uz", [math]),
            ("Sardor Yusupov", "sardor_dev", "+998903334455", "sardor@markaz.uz", [python_subj]),
            ("Bobur Aliyev", "bobur_fizika", "+998904445566", "bobur@markaz.uz", [physics, math]),
        ]
        teachers = []
        for full_name, login, phone, email, subjs in teachers_data:
            t = User.objects.filter(login=login).first()
            if not t:
                t = User.objects.create_user(
                    login=login, password="teacher123", full_name=full_name,
                    phone=phone, email=email, role=User.Role.TEACHER, must_change_password=False
                )
            teachers.append(t)
            prof, _ = TeacherProfile.objects.get_or_create(user=t)
            prof.subjects.set(subjs)

        # 4. Guruhlar
        groups_data = [
            ("ENG-01", created_courses[0], teachers[0], "1,3,5", "09:00", "10:30", today - timedelta(days=60), 12, "101-xona"),
            ("ENG-02 (IELTS)", created_courses[1], teachers[0], "2,4,6", "14:00", "15:30", today - timedelta(days=45), 10, "102-xona"),
            ("MATH-01", created_courses[2], teachers[1], "1,3,5", "11:00", "12:30", today - timedelta(days=75), 14, "201-xona"),
            ("MATH-02 (Milliy)", created_courses[3], teachers[1], "2,4,6", "16:00", "17:30", today - timedelta(days=30), 12, "202-xona"),
            ("PY-01 (Backend)", created_courses[4], teachers[2], "1,3,5", "18:30", "20:00", today - timedelta(days=40), 15, "Kompyuter zali 1"),
            ("WEB-01 (Frontend)", created_courses[5], teachers[2], "2,4,6", "18:30", "20:00", today - timedelta(days=20), 15, "Kompyuter zali 2"),
        ]
        groups = []
        for name, course, teacher, days, start_t, end_t, start_d, cap, room in groups_data:
            g, _ = Group.objects.get_or_create(
                name=name,
                defaults={
                    "course": course, "teacher": teacher, "days": days,
                    "start_time": start_t, "end_time": end_t,
                    "start_date": start_d, "capacity": cap, "room": room, "is_archived": False
                }
            )
            groups.append(g)

        # 5. O'quvchilar
        students_data = [
            ("Jasur Abdullayev", "jasur", "+998911234501", "jasur@mail.uz"),
            ("Madina Karimova", "madina", "+998911234502", "madina@mail.uz"),
            ("Shohruhbek Norov", "shohruh", "+998911234503", "shohruh@mail.uz"),
            ("Nodira Saidova", "nodira", "+998911234504", "nodira@mail.uz"),
            ("Bekzod Usmonov", "bekzod", "+998911234505", "bekzod@mail.uz"),
            ("Gulnoza Tosheva", "gulnoza", "+998911234506", "gulnoza@mail.uz"),
            ("Otabek Qodirov", "otabek", "+998911234507", "otabek@mail.uz"),
            ("Laylo Yoqubova", "laylo", "+998911234508", "laylo@mail.uz"),
            ("Doniyor Xolmatov", "doniyor", "+998911234509", "doniyor@mail.uz"),
            ("Shahnoza Ergasheva", "shahnoza", "+998911234510", "shahnoza@mail.uz"),
        ]
        students = []
        for full_name, login, phone, email in students_data:
            s = User.objects.filter(login=login).first()
            if not s:
                s = User.objects.create_user(
                    login=login, password="student123", full_name=full_name,
                    phone=phone, email=email, role=User.Role.STUDENT, must_change_password=False
                )
            students.append(s)

        # 6. A'zoliklar (Enrollments)
        # Guruhlarga o'quvchilarni taqsimlash
        enrolled_count = 0
        for i, student in enumerate(students):
            # Har bir o'quvchi 1-2 ta guruhga a'zo
            g1 = groups[i % len(groups)]
            if not Enrollment.objects.filter(student=student, group=g1).exists():
                e1 = Enrollment.objects.create(
                    student=student, group=g1, status=Enrollment.Status.ACTIVE,
                    monthly_price=g1.course.monthly_price,
                    activated_on=g1.start_date
                )
                enrolled_count += 1

            if i % 2 == 0:
                g2 = groups[(i + 2) % len(groups)]
                if not Enrollment.objects.filter(student=student, group=g2).exists():
                    e2 = Enrollment.objects.create(
                        student=student, group=g2, status=Enrollment.Status.ACTIVE,
                        monthly_price=g2.course.monthly_price,
                        activated_on=g2.start_date
                    )
                    enrolled_count += 1
            elif i % 3 == 0:
                # Kutilayotgan ariza
                g_pend = groups[(i + 3) % len(groups)]
                if not Enrollment.objects.filter(student=student, group=g_pend).exists():
                    Enrollment.objects.create(
                        student=student, group=g_pend, status=Enrollment.Status.PENDING,
                        monthly_price=g_pend.course.monthly_price
                    )

        # 7. To'lovlar (Payments)
        admin_user = User.objects.filter(role=User.Role.ADMIN).first()
        payment_count = 0
        active_enrollments = Enrollment.objects.filter(status=Enrollment.Status.ACTIVE).select_related("student", "group__course")
        for e in active_enrollments:
            # Har bir a'zo uchun kamida 1 ta to'lov
            p_date = e.activated_on + timedelta(days=2)
            if not Payment.objects.filter(student=e.student, group=e.group).exists():
                Payment.objects.create(
                    student=e.student, group=e.group,
                    amount=e.monthly_price or e.group.course.monthly_price,
                    method=random.choice([Payment.Method.CASH, Payment.Method.CARD, Payment.Method.TRANSFER]),
                    paid_on=p_date, note="1-oylik to'lov", received_by=admin_user
                )
                payment_count += 1

        # 8. Davomat (Attendance)
        attendance_count = 0
        for group in groups:
            cur_date = group.start_date
            while cur_date <= today:
                # Guruh kunlariga mos kelishini tekshirish (1=Du, 7=Yak)
                iso_day = str(cur_date.isoweekday())
                if iso_day in group.days.split(","):
                    group_students = [e.student for e in group.enrollments.filter(status=Enrollment.Status.ACTIVE, activated_on__lte=cur_date)]
                    for st in group_students:
                        if not Attendance.objects.filter(group=group, student=st, date=cur_date).exists():
                            status = random.choices(
                                [Attendance.Status.PRESENT, Attendance.Status.LATE, Attendance.Status.EXCUSED, Attendance.Status.ABSENT],
                                weights=[75, 10, 5, 10]
                            )[0]
                            Attendance.objects.create(
                                group=group, student=st, date=cur_date,
                                status=status, marked_by=group.teacher
                            )
                            attendance_count += 1
                cur_date += timedelta(days=1)

        self.stdout.write(self.style.SUCCESS(
            f"Demo ma'lumotlar muvaffaqiyatli yaratildi!\n"
            f"  - Fanlar: {Subject.objects.count()} ta\n"
            f"  - Kurslar: {Course.objects.count()} ta\n"
            f"  - O'qituvchilar: {len(teachers)} ta\n"
            f"  - Guruhlar: {len(groups)} ta\n"
            f"  - O'quvchilar: {len(students)} ta\n"
            f"  - Faol a'zoliklar: {enrolled_count} ta\n"
            f"  - To'lovlar: {payment_count} ta\n"
            f"  - Davomat yozuvlari: {attendance_count} ta"
        ))
