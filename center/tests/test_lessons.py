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
        self.assertContains(r, "Alifbo")
        self.assertContains(r, "Grammatika")
        self.assertNotContains(r, "Begona")
        self.assertNotContains(r, "Yashirin")

    def test_foreign_and_inactive_lessons_are_404(self):
        for lesson in (self.foreign, self.inactive):
            self.assertEqual(self.client.get(reverse("student:lesson_detail", args=[lesson.pk])).status_code, 404)
            self.assertEqual(self.client.post(reverse("student:lesson_toggle", args=[lesson.pk])).status_code, 404)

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

    def test_toggle_marks_and_unmarks(self):
        url = reverse("student:lesson_toggle", args=[self.lesson1.pk])
        self.client.post(url)
        p = LessonProgress.objects.get(student=self.student, lesson=self.lesson1)
        self.assertTrue(p.is_completed)
        self.assertIsNotNone(p.completed_at)
        self.assertContains(self.client.get(reverse("student:lessons")), "50%")
        self.client.post(url)
        p.refresh_from_db()
        self.assertFalse(p.is_completed)
        self.assertIsNone(p.completed_at)

    def test_toggle_requires_post(self):
        self.assertEqual(self.client.get(reverse("student:lesson_toggle", args=[self.lesson1.pk])).status_code, 405)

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
