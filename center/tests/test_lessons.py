"""Video darslar: ruxsatlar, o'zlashtirish belgisi, admin CRUD, xavfsizlik."""
from datetime import date

from django.test import TestCase
from django.urls import reverse

from center.models import LessonProgress, Subject, VideoLesson

from .factories import enroll, make_admin, make_group, make_student, make_teacher

YT = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


class StudentLessonTests(TestCase):
    def setUp(self):
        self.student = make_student()
        self.group = make_group()
        self.subject = self.group.course.subject
        enroll(self.student, self.group, on=date(2026, 1, 10))
        self.lesson1 = VideoLesson.objects.create(subject=self.subject, title="Alifbo", video_url=YT, order=1)
        self.lesson2 = VideoLesson.objects.create(subject=self.subject, course=self.group.course, title="Grammatika",
                                                  video_url="https://cdn.example.com/v.mp4?x=1", order=2)
        other = Subject.objects.create(name="Sinov fani XYZ")
        self.foreign = VideoLesson.objects.create(subject=other, title="Begona", video_url=YT)
        self.inactive = VideoLesson.objects.create(subject=self.subject, title="Yashirin", video_url=YT, is_active=False)
        self.client.force_login(self.student)

    def test_list_shows_only_my_active_lessons(self):
        r = self.client.get(reverse("student:lessons"))
        self.assertContains(r, "2 ta video dars")  # fan kartochkasi: faqat faol va o'z darslari
        self.assertContains(r, reverse("student:subject_lessons", args=[self.subject.pk]))
        self.assertNotContains(r, "Sinov fani XYZ")
        r = self.client.get(reverse("student:subject_lessons", args=[self.subject.pk]))
        self.assertContains(r, "Alifbo")
        self.assertContains(r, "Grammatika")
        self.assertNotContains(r, "Begona")
        self.assertNotContains(r, "Yashirin")

    def test_foreign_and_inactive_lessons_are_404(self):
        for lesson in (self.foreign, self.inactive):
            self.assertEqual(self.client.get(reverse("student:lesson_detail", args=[lesson.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("student:lesson_mark", args=[lesson.pk]),
                                              {"status": "done"}).status_code, 404)

    def test_lesson_of_other_course_hidden(self):
        other_group = make_group("ENG-02")  # o'sha fan, boshqa kurs
        lesson = VideoLesson.objects.create(subject=self.subject, course=other_group.course, title="Boshqa kurs", video_url=YT)
        self.assertEqual(self.client.get(reverse("student:lesson_detail", args=[lesson.pk])).status_code, 404)

    def test_not_enrolled_student_sees_nothing(self):
        self.client.force_login(make_student("vali", "Vali"))
        r = self.client.get(reverse("student:lessons"))
        self.assertNotContains(r, "Alifbo")
        self.assertEqual(self.client.get(reverse("student:lesson_detail", args=[self.lesson1.pk])).status_code, 404)

    def test_detail_renders_embed_and_navigation(self):
        r = self.client.get(reverse("student:lesson_detail", args=[self.lesson1.pk]))
        self.assertContains(r, "youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertContains(r, reverse("student:lesson_detail", args=[self.lesson2.pk]))
        r = self.client.get(reverse("student:lesson_detail", args=[self.lesson2.pk]))
        self.assertContains(r, "<video")

    def mark(self, lesson, status):
        return self.client.post(reverse("student:lesson_mark", args=[lesson.pk]), {"status": status})

    def test_mark_done_review_none(self):
        self.mark(self.lesson1, "done")
        p = LessonProgress.objects.get(student=self.student, lesson=self.lesson1)
        self.assertTrue(p.is_completed)
        self.assertFalse(p.needs_review)
        self.assertIsNotNone(p.completed_at)
        self.assertContains(self.client.get(reverse("student:lessons")), "50%")

        self.mark(self.lesson1, "review")  # tushunmadim — o'rganilgan belgisi olinadi
        p.refresh_from_db()
        self.assertFalse(p.is_completed)
        self.assertTrue(p.needs_review)
        self.assertIsNone(p.completed_at)

        self.mark(self.lesson1, "none")
        p.refresh_from_db()
        self.assertFalse(p.is_completed or p.needs_review)

    def test_invalid_status_rejected(self):
        self.mark(self.lesson1, "hack")
        self.assertFalse(LessonProgress.objects.exists())

    def test_review_list_and_dashboard_reminder(self):
        self.mark(self.lesson2, "review")
        r = self.client.get(reverse("student:lessons"))
        self.assertContains(r, "Takrorlash ro'yxati: 1 ta")
        self.assertContains(r, "1 ta takrorlash kerak")
        r = self.client.get(reverse("student:dashboard"))
        self.assertContains(r, "Takrorlash ro'yxatingizda 1 ta dars bor")
        r = self.client.get(reverse("student:lesson_detail", args=[self.lesson2.pk]))
        self.assertContains(r, "Endi tushundim")

    def test_mark_requires_post(self):
        self.assertEqual(self.client.get(reverse("student:lesson_mark", args=[self.lesson1.pk])).status_code, 405)

    def test_search_by_topic(self):
        VideoLesson.objects.filter(pk=self.lesson2.pk).update(description="Present Simple zamoni tushuntiriladi")
        r = self.client.get(reverse("student:lessons"), {"q": "present simple"})
        self.assertContains(r, "natijalar: 1 ta")
        self.assertContains(r, reverse("student:lesson_detail", args=[self.lesson2.pk]))
        r = self.client.get(reverse("student:lessons"), {"q": "Begona"})  # boshqa fan darsi topilmaydi
        self.assertContains(r, "natijalar: 0 ta")

    def test_subject_library_page(self):
        url = reverse("student:subject_lessons", args=[self.subject.pk])
        r = self.client.get(url)
        self.assertContains(r, "Alifbo")
        self.assertContains(r, "Grammatika")
        self.assertNotContains(r, "Yashirin")
        r = self.client.get(url, {"q": "alifbo"})
        self.assertContains(r, "Alifbo")
        self.assertNotContains(r, "Grammatika")

    def test_subject_library_of_foreign_subject_is_404(self):
        r = self.client.get(reverse("student:subject_lessons", args=[self.foreign.subject_id]))
        self.assertEqual(r.status_code, 404)

    def test_enrolled_subject_without_videos_is_listed(self):
        VideoLesson.objects.filter(subject=self.subject).delete()
        r = self.client.get(reverse("student:lessons"))
        self.assertContains(r, "hali video qo'shilmagan")

    def test_other_roles_forbidden(self):
        self.client.force_login(make_teacher())
        self.assertEqual(self.client.get(reverse("student:lessons")).status_code, 403)


class AdminLessonTests(TestCase):
    def setUp(self):
        self.client.force_login(make_admin())
        self.group = make_group()
        self.subject = self.group.course.subject

    def data(self, **kw):
        d = {"subject": self.subject.pk, "course": "", "title": "Kirish", "video_url": YT, "description": "",
             "duration_minutes": 20, "order": 1, "is_active": "on"}
        d.update(kw)
        return d

    def test_create_edit_delete(self):
        r = self.client.post(reverse("panel:lesson_create"), self.data())
        self.assertRedirects(r, reverse("panel:lessons"), fetch_redirect_response=False)
        lesson = VideoLesson.objects.get()
        self.assertContains(self.client.get(reverse("panel:lessons")), "Kirish")
        self.client.post(reverse("panel:lesson_edit", args=[lesson.pk]), self.data(title="Yangi nom"))
        lesson.refresh_from_db()
        self.assertEqual(lesson.title, "Yangi nom")
        LessonProgress.objects.create(student=make_student(), lesson=lesson, needs_review=True)
        r = self.client.get(reverse("panel:lessons"))
        self.assertContains(r, '<span class="tag tag-pending">1</span>')
        self.assertContains(self.client.get(reverse("panel:subjects")), reverse("panel:lessons") + f"?subject={self.subject.pk}")
        self.client.post(reverse("panel:lesson_delete", args=[lesson.pk]))
        self.assertFalse(VideoLesson.objects.exists())

    def test_rejects_unsafe_url(self):
        r = self.client.post(reverse("panel:lesson_create"), self.data(video_url="javascript:alert(1)"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(VideoLesson.objects.exists())

    def test_rejects_course_of_other_subject(self):
        other = Subject.objects.create(name="Sinov fani XYZ")
        r = self.client.post(reverse("panel:lesson_create"), self.data(subject=other.pk, course=self.group.course.pk))
        self.assertContains(r, "boshqa fanga tegishli")
        self.assertFalse(VideoLesson.objects.exists())

    def test_bad_filter_params_do_not_crash(self):
        for name in ("panel:lessons", "panel:courses", "panel:groups", "panel:payments", "panel:debts"):
            for param in ("subject", "teacher", "group"):
                r = self.client.get(reverse(name), {param: "abc"})
                self.assertEqual(r.status_code, 200, f"{name}?{param}=abc")
        self.assertEqual(self.client.get(reverse("panel:attendance"), {"group": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("panel:lesson_create"), {"subject": "abc"}).status_code, 200)

    def test_finish_next_cannot_redirect_outside(self):
        student = make_student()
        e = enroll(student, self.group, on=date(2026, 1, 10))
        r = self.client.post(reverse("panel:enrollment_finish", args=[e.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(r, reverse("panel:group_detail", args=[self.group.pk]), fetch_redirect_response=False)


class StudentFilterTests(TestCase):
    def test_student_courses_bad_subject(self):
        self.client.force_login(make_student())
        self.assertEqual(self.client.get(reverse("student:courses"), {"subject": "abc"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("home"), {"subject": "99999999999999999999"}).status_code, 200)
