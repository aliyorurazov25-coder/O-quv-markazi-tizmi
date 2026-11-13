from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .factories import PASSWORD, make_admin, make_student, make_teacher


class LoginRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.url = reverse("accounts:login")

    def login(self, email, password):
        return self.client.post(self.url, {"email": email, "password": password})

    def test_successful_logins_are_not_counted(self):
        """Eski xato: muvaffaqiyatli kirishlar ham sanalib, butun markaz bloklanardi."""
        students = [make_student(f"s{i}@test.uz", f"S{i}") for i in range(15)]
        for s in students:
            r = self.login(s.email, PASSWORD)
            self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
            self.client.logout()

    @override_settings(LOGIN_MAX_FAILURES=5)
    def test_failures_lock_only_that_email(self):
        victim = make_student("v@test.uz", "V")
        other = make_student("o@test.uz", "O")
        for _ in range(5):
            self.login(victim.email, "noto'g'ri")
        r = self.login(victim.email, PASSWORD)  # to'g'ri parol bilan ham bloklangan
        self.assertContains(r, "Juda ko&#x27;p")
        r = self.login(other.email, PASSWORD)   # boshqa foydalanuvchi bemalol kiradi
        self.assertEqual(r.status_code, 302)

    def test_inactive_user_cannot_login(self):
        s = make_student()
        s.is_active = False
        s.save()
        self.assertEqual(self.login(s.email, PASSWORD).status_code, 200)


class PasswordTests(TestCase):
    def test_bootstrap_admin_must_change_password(self):
        """Eski xato: admin standart parolni almashtira olmasdi."""
        make_admin(must_change_password=True)
        self.client.login(email="admin@test.uz", password=PASSWORD)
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
        other_device.login(email=s.email, password=PASSWORD)
        self.assertEqual(other_device.get(reverse("student:dashboard")).status_code, 200)

        self.client.login(email=s.email, password=PASSWORD)
        self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": "Boshqa-Parol-77", "new_password2": "Boshqa-Parol-77"})
        self.assertEqual(self.client.get(reverse("student:dashboard")).status_code, 200)  # joriy sessiya saqlanadi
        self.assertEqual(other_device.get(reverse("student:dashboard")).status_code, 302)  # boshqasi yopildi

    def test_weak_password_rejected_on_register(self):
        r = self.client.post(reverse("accounts:register"), {
            "full_name": "Test", "email": "t@test.uz", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(email="t@test.uz").exists())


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
