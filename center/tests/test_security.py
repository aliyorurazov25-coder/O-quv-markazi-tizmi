from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .factories import PASSWORD, make_admin, make_student, make_teacher


class LoginRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("accounts:login")

    def login(self, login, password):
        return self.client.post(self.url, {"login": login, "password": password})

    def test_successful_logins_are_not_counted(self):
        """Eski xato: muvaffaqiyatli kirishlar ham sanalib, butun markaz bloklanardi."""
        students = [make_student(f"s{i}", f"S{i}") for i in range(15)]
        for s in students:
            r = self.login(s.login, PASSWORD)
            self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
            self.client.logout()

    @override_settings(LOGIN_MAX_FAILURES=5)
    def test_failures_lock_only_that_email(self):
        victim = make_student("victim", "V")
        other = make_student("other", "O")
        for _ in range(5):
            self.login(victim.login, "noto'g'ri")
        r = self.login(victim.login, PASSWORD)  # to'g'ri parol bilan ham bloklangan
        self.assertContains(r, "Juda ko&#x27;p")
        r = self.login(other.login, PASSWORD)   # boshqa foydalanuvchi bemalol kiradi
        self.assertEqual(r.status_code, 302)

    def test_inactive_user_cannot_login(self):
        s = make_student()
        s.is_active = False
        s.save()
        self.assertEqual(self.login(s.login, PASSWORD).status_code, 200)


class PasswordTests(TestCase):
    def test_bootstrap_admin_must_change_password(self):
        """Eski xato: admin standart parolni almashtira olmasdi."""
        make_admin(must_change_password=True)
        self.client.login(login="admin", password=PASSWORD)
        r = self.client.get(reverse("panel:dashboard"))
        self.assertRedirects(r, reverse("accounts:password_change"))
        r = self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": "Yangi-Parol-2026!", "new_password2": "Yangi-Parol-2026!"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get(reverse("panel:dashboard")).status_code, 200)

    def test_password_change_logs_out_other_sessions(self):
        """Eski xato: parol almashtirilsa ham eski kirishlar ishlayverardi."""
        s = make_student()
        other_device = self.client_class()
        other_device.login(login=s.login, password=PASSWORD)
        self.assertEqual(other_device.get(reverse("student:dashboard")).status_code, 200)

        self.client.login(login=s.login, password=PASSWORD)
        self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": "Boshqa-Parol-77", "new_password2": "Boshqa-Parol-77"})
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 200)  # joriy sessiya saqlanadi
        self.assertEqual(other_device.get(reverse("student:dashboard")).status_code, 302)  # boshqasi yopildi

    def test_weak_password_rejected_on_register(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "Test", "login": "test_user", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(login="test_user").exists())


class AccessControlTests(TestCase):
    def test_role_separation(self):
        s = make_student()
        t = make_teacher()
        self.client.force_login(s)
        self.assertEqual(self.client.get(reverse("panel:dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("teacher:dashboard")).status_code, 403)
        self.client.force_login(t)
        self.assertEqual(self.client.get(reverse("panel:students")).status_code, 403)
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        r = self.client.get(reverse("panel:dashboard"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("accounts:login"), r["Location"])

    def test_logout_requires_post(self):
        self.client.force_login(make_student())
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)

    def test_security_headers(self):
        r = self.client.get(reverse("accounts:login"))
        self.assertIn("script-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")


class LoginFieldTests(TestCase):
    """Kirish email o'rniga login orqali (email bilan kirish ham qo'llab-quvvatlanadi)."""

    def setUp(self):
        cache.clear()
        self.user = make_student("ali_valiyev")
        self.user.email = "ali@test.uz"
        self.user.save()
        self.url = reverse("accounts:login")

    def test_form_shows_login_label(self):
        r = self.client.get(self.url)
        self.assertContains(r, ">Login")
        self.assertNotContains(r, 'type="email"')

    def test_login_with_login_case_insensitive(self):
        r = self.client.post(self.url, {"login": "Ali_Valiyev", "password": PASSWORD})
        self.assertEqual(r.status_code, 302)

    def test_login_with_email_still_works(self):
        r = self.client.post(self.url, {"login": "ali@test.uz", "password": PASSWORD})
        self.assertEqual(r.status_code, 302)

    def test_wrong_password_message(self):
        r = self.client.post(self.url, {"login": "ali_valiyev", "password": "xato"})
        self.assertContains(r, "Login yoki parol noto&#x27;g&#x27;ri")

    def test_register_with_login_and_optional_email(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "Vali", "login": "vali", "password1": "Kuchli-Parol-2026", "password2": "Kuchli-Parol-2026"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.get(login="vali").email, "")

    def test_duplicate_login_rejected(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "X", "login": "ALI_VALIYEV", "password1": "Kuchli-Parol-2026", "password2": "Kuchli-Parol-2026"})
        self.assertContains(r, "Bu login band")


class InputHardeningTests(TestCase):
    """Yangi funksiyalardagi xatolar uchun regressiya testlari."""

    def test_apply_next_does_not_redirect_to_external_site(self):
        from .factories import make_group
        student = make_student()
        group = make_group()
        self.client.force_login(student)
        r = self.client.post(reverse("student:apply", args=[group.pk]), {"next": "https://evil.example/phish"})
        self.assertRedirects(r, reverse("student:courses"), fetch_redirect_response=False)

    def test_apply_next_allows_local_url(self):
        from .factories import make_group
        student = make_student()
        group = make_group()
        self.client.force_login(student)
        r = self.client.post(reverse("student:apply", args=[group.pk]), {"next": reverse("home")})
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)

    def test_home_ignores_non_numeric_subject(self):
        r = self.client.get(reverse("home"), {"subject": "abc"})
        self.assertEqual(r.status_code, 200)

    def test_payments_ignores_non_numeric_group(self):
        self.client.force_login(make_admin())
        r = self.client.get(reverse("panel:payments"), {"group": "abc"})
        self.assertEqual(r.status_code, 200)

    def test_video_embed_rejects_unsafe_scheme(self):
        from center.models import VideoLesson
        self.assertEqual(VideoLesson(video_url="javascript:alert(1)").embed_url, "")
        self.assertIn("youtube-nocookie.com/embed/dQw4w9WgXcQ",
                      VideoLesson(video_url="https://youtu.be/dQw4w9WgXcQ").embed_url)
