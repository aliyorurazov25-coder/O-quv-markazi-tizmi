from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models
from django.db.models import Q

from .validators import login_validator, normalize_phone, phone_validator


class UserManager(BaseUserManager):
    """Tizimga login bilan kiriladi (katta-kichik harfga sezgir emas). Email ixtiyoriy."""

    use_in_migrations = True

    def get_by_natural_key(self, login):
        return self.get(login__iexact=login)

    def _create_user(self, login, password, **extra):
        if not login:
            raise ValueError("Login majburiy")
        if extra.get("email"):
            extra["email"] = self.normalize_email(extra["email"]).lower()
        user = self.model(login=login.strip().lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, login, password=None, **extra):
        extra.setdefault("role", User.Role.STUDENT)
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(login, password, **extra)

    def create_superuser(self, login, password=None, **extra):
        extra.update(role=User.Role.ADMIN, is_staff=True, is_superuser=True)
        return self._create_user(login, password, **extra)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrator"
        TEACHER = "teacher", "O'qituvchi"
        STUDENT = "student", "O'quvchi"

    username = None
    first_name = None
    last_name = None

    login = models.CharField("Login", max_length=50, unique=True, validators=[login_validator],
                             help_text="Lotin harflari, raqamlar va . _ - belgilari (3–50 ta)")
    email = models.EmailField("Email", blank=True)
    full_name = models.CharField("F.I.Sh.", max_length=150)
    phone = models.CharField("Telefon", max_length=13, blank=True, validators=[phone_validator],
                             help_text="Format: +998901234567")
    role = models.CharField("Rol", max_length=10, choices=Role.choices, default=Role.STUDENT, db_index=True)
    must_change_password = models.BooleanField("Parolni almashtirishi shart", default=False)

    USERNAME_FIELD = "login"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    class Meta:
        verbose_name = "Foydalanuvchi"
        verbose_name_plural = "Foydalanuvchilar"
        ordering = ["full_name"]
        # Login va email save() da kichik harfga o'tkaziladi, shuning uchun oddiy unikal indeks
        # katta-kichik harfga sezgir bo'lmagan unikallikni ta'minlaydi. Ifodali (Lower) indekslar
        # SQL Server'da qo'llab-quvvatlanmaydi — ular jimgina tashlab ketilardi.
        constraints = [
            # Email ixtiyoriy, lekin kiritilgan bo'lsa takrorlanmasligi kerak (filtrlangan indeks).
            # Shart "email > ''" ko'rinishida: SQL Server filtrlangan indeksda NOT ni qabul qilmaydi.
            models.UniqueConstraint(fields=["email"], condition=Q(email__gt=""), name="user_email_unique_if_set"),
        ]

    def __str__(self):
        return self.full_name or self.login

    def save(self, *args, **kwargs):
        self.login = (self.login or "").strip().lower()
        self.email = (self.email or "").strip().lower()
        self.phone = normalize_phone(self.phone)
        super().save(*args, **kwargs)

    def get_full_name(self):
        return self.full_name

    def get_short_name(self):
        return self.full_name.split(" ")[0] if self.full_name else self.login

    @property
    def is_admin(self):
        return self.role == self.Role.ADMIN

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT
