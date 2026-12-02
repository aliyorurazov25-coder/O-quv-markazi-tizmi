"""
O'quv markazi domen modellari.

Asosiy tamoyillar (oldingi versiyadagi kamchiliklarni tuzatish uchun):
  * Moliyaviy ma'lumot hech qachon o'chirilmaydi: to'lov "bekor qilinadi", o'quvchi
    "nofaol" qilinadi, guruh "arxivlanadi". Bog'lanishlar on_delete=PROTECT — shuning uchun
    panel'dagi "o'chirish" faqat tarixi YO'Q (xato kiritilgan) yozuvlar uchun ishlaydi;
    tarixi bor yozuvni o'chirishga urinish ProtectedError bilan rad etiladi.
  * A'zolik (Enrollment) — davr: qayta qo'shilgan o'quvchi uchun YANGI yozuv yaratiladi,
    eski davr qarzi saqlanib qoladi.
  * Oylik narx a'zolik faollashgan paytda a'zolikka nusxalanadi — kurs narxi o'zgarsa,
    o'tgan davrlar qayta hisoblanmaydi. Admin chegirma narx ham qo'ya oladi.
  * Har bir muhim amal AuditLog ga yoziladi.
"""
import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

User = settings.AUTH_USER_MODEL


class TimeStamped(models.Model):
    created_at = models.DateTimeField("Yaratilgan", auto_now_add=True)
    updated_at = models.DateTimeField("Yangilangan", auto_now=True)

    class Meta:
        abstract = True


class Subject(TimeStamped):
    # SQL Server'da (CI collation) unikallik katta-kichik harfga sezgir emas;
    # boshqa bazalarda bu forma darajasida (iexact) tekshiriladi.
    name = models.CharField("Fan nomi", max_length=100, unique=True)
    description = models.TextField("Tavsif", blank=True)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Fan"
        verbose_name_plural = "Fanlar"
        ordering = ["name"]

    def __str__(self):
        return self.name


class TeacherProfile(TimeStamped):
    user = models.OneToOneField(User, on_delete=models.PROTECT, related_name="teacher_profile",
                                limit_choices_to={"role": "teacher"})
    subjects = models.ManyToManyField(Subject, verbose_name="Fanlar", blank=True, related_name="teachers")
    bio = models.TextField("Qisqacha ma'lumot", blank=True)

    class Meta:
        verbose_name = "O'qituvchi profili"
        verbose_name_plural = "O'qituvchi profillari"

    def __str__(self):
        return str(self.user)


class Course(TimeStamped):
    name = models.CharField("Kurs nomi", max_length=150)
    subject = models.ForeignKey(Subject, verbose_name="Fan", on_delete=models.PROTECT, related_name="courses")
    description = models.TextField("Tavsif", blank=True)
    monthly_price = models.PositiveIntegerField("Oylik narx (so'm)")
    duration_months = models.PositiveSmallIntegerField("Davomiyligi (oy)", default=3, validators=[MinValueValidator(1)])
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Kurs"
        verbose_name_plural = "Kurslar"
        ordering = ["subject__name", "name"]

    def __str__(self):
        return f"{self.name} ({self.subject})"


class Group(TimeStamped):
    WEEKDAYS = [("1", "Du"), ("2", "Se"), ("3", "Chor"), ("4", "Pay"), ("5", "Ju"), ("6", "Sha"), ("7", "Yak")]

    name = models.CharField("Guruh nomi", max_length=50, unique=True)
    course = models.ForeignKey(Course, verbose_name="Kurs", on_delete=models.PROTECT, related_name="groups")
    teacher = models.ForeignKey(User, verbose_name="O'qituvchi", on_delete=models.PROTECT, null=True, blank=True,
                                related_name="teaching_groups", limit_choices_to={"role": "teacher", "is_active": True})
    days = models.CharField("Dars kunlari", max_length=20, blank=True, help_text="Masalan: 1,3,5 (Du, Chor, Ju)")
    start_time = models.TimeField("Boshlanish vaqti", null=True, blank=True)
    end_time = models.TimeField("Tugash vaqti", null=True, blank=True)
    start_date = models.DateField("Boshlanish sanasi")
    capacity = models.PositiveSmallIntegerField("Sig'im (o'rin)", default=15, validators=[MinValueValidator(1)])
    room = models.CharField("Xona", max_length=30, blank=True)
    is_archived = models.BooleanField("Arxivlangan", default=False, db_index=True)

    class Meta:
        verbose_name = "Guruh"
        verbose_name_plural = "Guruhlar"
        ordering = ["is_archived", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "Tugash vaqti boshlanishdan keyin bo'lishi kerak"})
        # O'qituvchi shu kurs fanini o'qitishi kerak
        if self.teacher_id and self.course_id:
            profile = getattr(self.teacher, "teacher_profile", None)
            if profile and profile.subjects.exists() and not profile.subjects.filter(pk=self.course.subject_id).exists():
                raise ValidationError({"teacher": f"Bu o'qituvchi \"{self.course.subject}\" fanidan dars bermaydi"})

    @property
    def days_display(self):
        names = dict(self.WEEKDAYS)
        return ", ".join(names.get(d.strip(), d) for d in self.days.split(",") if d.strip())

    @property
    def schedule_display(self):
        parts = [self.days_display]
        if self.start_time:
            t = self.start_time.strftime("%H:%M")
            if self.end_time:
                t += "–" + self.end_time.strftime("%H:%M")
            parts.append(t)
        return ", ".join(p for p in parts if p) or "—"

    def active_count(self):
        return self.enrollments.filter(status=Enrollment.Status.ACTIVE).count()

    @property
    def free_seats(self):
        return max(0, self.capacity - self.active_count())


class Enrollment(TimeStamped):
    """O'quvchining guruhdagi bitta a'zolik davri."""

    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        ACTIVE = "active", "Faol"
        REJECTED = "rejected", "Rad etilgan"
        FINISHED = "finished", "Tugatgan"

    # Ruxsat etilgan holat o'tishlari (masalan, faol a'zolikni "rad etish" mumkin emas)
    TRANSITIONS = {
        Status.PENDING: {Status.ACTIVE, Status.REJECTED},
        Status.ACTIVE: {Status.FINISHED},
        Status.REJECTED: set(),
        Status.FINISHED: set(),
    }

    student = models.ForeignKey(User, verbose_name="O'quvchi", on_delete=models.PROTECT, related_name="enrollments",
                                limit_choices_to={"role": "student"})
    group = models.ForeignKey(Group, verbose_name="Guruh", on_delete=models.PROTECT, related_name="enrollments")
    status = models.CharField("Holat", max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    monthly_price = models.PositiveIntegerField("Oylik narx (so'm)", null=True, blank=True,
                                                help_text="Faollashganda kurs narxidan nusxalanadi; chegirma uchun o'zgartiring")
    activated_on = models.DateField("Qabul qilingan sana", null=True, blank=True)
    ended_on = models.DateField("Chiqqan sana", null=True, blank=True)
    note = models.CharField("Izoh", max_length=255, blank=True)

    class Meta:
        verbose_name = "A'zolik"
        verbose_name_plural = "A'zoliklar"
        ordering = ["-created_at"]
        constraints = [
            # Bir guruhda bir vaqtda faqat bitta ochiq (kutilayotgan yoki faol) a'zolik
            models.UniqueConstraint(fields=["student", "group"], condition=Q(status__in=["pending", "active"]),
                                    name="one_open_enrollment_per_group"),
        ]

    def __str__(self):
        return f"{self.student} → {self.group} ({self.get_status_display()})"

    def can_transition(self, new_status):
        return new_status in self.TRANSITIONS[self.status]

    @transaction.atomic
    def transition(self, new_status, *, monthly_price=None, on_date=None):
        if not self.can_transition(new_status):
            raise ValidationError(
                f"\"{self.get_status_display()}\" holatidan \"{self.Status(new_status).label}\" holatiga o'tib bo'lmaydi")
        today = on_date or timezone.localdate()
        if new_status == self.Status.ACTIVE:
            # Guruh qatorini qulflaymiz: ikki admin bir vaqtda oxirgi joyni band qila olmasin
            # (SQL Server'da UPDLOCK; SQLite'da yozuvlar baribir ketma-ket bajariladi)
            group = Group.objects.select_for_update().select_related("course").get(pk=self.group_id)
            if group.is_archived:
                raise ValidationError("Arxivlangan guruhga qabul qilib bo'lmaydi")
            if group.free_seats <= 0:
                raise ValidationError("Guruhda bo'sh joy qolmagan")
            self.activated_on = today
            self.monthly_price = group.course.monthly_price if monthly_price is None else monthly_price
        elif new_status == self.Status.FINISHED:
            self.ended_on = today
        self.status = new_status
        self.save()


class Payment(TimeStamped):
    class Method(models.TextChoices):
        CASH = "cash", "Naqd"
        CARD = "card", "Karta"
        TRANSFER = "transfer", "O'tkazma"

    student = models.ForeignKey(User, verbose_name="O'quvchi", on_delete=models.PROTECT, related_name="payments",
                                limit_choices_to={"role": "student"})
    group = models.ForeignKey(Group, verbose_name="Guruh", on_delete=models.PROTECT, related_name="payments")
    amount = models.PositiveIntegerField("Summa (so'm)", validators=[MinValueValidator(1)])
    method = models.CharField("To'lov usuli", max_length=10, choices=Method.choices, default=Method.CASH)
    paid_on = models.DateField("To'lov sanasi", default=timezone.localdate)
    note = models.CharField("Izoh", max_length=255, blank=True)
    received_by = models.ForeignKey(User, verbose_name="Qabul qildi", on_delete=models.PROTECT, null=True,
                                    related_name="received_payments")
    # O'chirish o'rniga bekor qilish — moliyaviy tarix saqlanadi
    is_cancelled = models.BooleanField("Bekor qilingan", default=False, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    cancel_reason = models.CharField("Bekor qilish sababi", max_length=255, blank=True)

    class Meta:
        verbose_name = "To'lov"
        verbose_name_plural = "To'lovlar"
        ordering = ["-paid_on", "-id"]

    def __str__(self):
        return f"#{self.receipt_no} {self.student} — {self.amount}"

    @property
    def receipt_no(self):
        return f"{self.pk:06d}" if self.pk else "—"


class Attendance(TimeStamped):
    class Status(models.TextChoices):
        PRESENT = "present", "Keldi"
        LATE = "late", "Kechikdi"
        EXCUSED = "excused", "Sababli"
        ABSENT = "absent", "Kelmadi"

    group = models.ForeignKey(Group, on_delete=models.PROTECT, related_name="attendance")
    student = models.ForeignKey(User, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField("Sana", db_index=True)
    status = models.CharField("Holat", max_length=10, choices=Status.choices)
    marked_by = models.ForeignKey(User, on_delete=models.PROTECT, null=True, related_name="+")

    class Meta:
        verbose_name = "Davomat"
        verbose_name_plural = "Davomat"
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["group", "student", "date"], name="attendance_unique_day")]

    @property
    def attended(self):
        return self.status in (self.Status.PRESENT, self.Status.LATE)


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+")
    action = models.CharField("Amal", max_length=40, db_index=True)
    object_type = models.CharField(max_length=40, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    description = models.CharField("Tavsif", max_length=500)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Audit yozuvi"
        verbose_name_plural = "Audit jurnali"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor}: {self.description}"


class VideoLesson(TimeStamped):
    # PROTECT: fan o'chirilganda uning darslari va o'quvchilar progressi jimgina yo'qolmasin
    subject = models.ForeignKey(Subject, verbose_name="Fan", on_delete=models.PROTECT, related_name="video_lessons")
    course = models.ForeignKey(Course, verbose_name="Kurs", on_delete=models.SET_NULL, null=True, blank=True, related_name="video_lessons")
    title = models.CharField("Dars mavzusi", max_length=200)
    description = models.TextField("Dars tavsifi va konspekt", blank=True)
    video_url = models.CharField("Video havola (YouTube / Vimeo / MP4)", max_length=500,
                                 help_text="Masalan: https://www.youtube.com/watch?v=... yoki to'g'ridan-to'g'ri video link")
    duration_minutes = models.PositiveSmallIntegerField("Davomiyligi (daqiqa)", default=15)
    order = models.PositiveSmallIntegerField("Tartib raqami", default=1)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Video dars"
        verbose_name_plural = "Video darslar"
        ordering = ["subject", "order", "id"]

    def __str__(self):
        return f"{self.subject.name} | {self.order}-dars: {self.title}"

    @property
    def embed_url(self):
        """YouTube/Vimeo havolalarini xavfsiz iframe embed havolasiga aylantiradi."""
        url = (self.video_url or "").strip()
        yt_match = re.search(r"(?:youtube\.com\/(?:watch\?v=|embed\/|v\/|shorts\/)|youtu\.be\/)([a-zA-Z0-9_-]{11})", url)
        if yt_match:
            return f"https://www.youtube-nocookie.com/embed/{yt_match.group(1)}?rel=0"
        vm_match = re.search(r"vimeo\.com\/(?:channels\/(?:\w+\/)?|groups\/([^\/]*)\/videos\/|album\/(\d+)\/video\/|video\/|)(\d+)", url)
        if vm_match:
            return f"https://player.vimeo.com/video/{vm_match.group(3)}"
        # Faqat http(s) havolalar — javascript:/data: kabi xavfli sxemalar rad etiladi
        return url if url.lower().startswith(("https://", "http://")) else ""

    @property
    def is_embeddable(self):
        return self.embed_url.startswith(("https://www.youtube-nocookie.com/embed/", "https://player.vimeo.com/video/"))

    @property
    def is_direct_video(self):
        url = (self.video_url or "").lower().split("?", 1)[0]
        return url.endswith((".mp4", ".webm", ".ogg"))


class LessonProgress(TimeStamped):
    student = models.ForeignKey(User, verbose_name="O'quvchi", on_delete=models.CASCADE, related_name="lesson_progress",
                                limit_choices_to={"role": "student"})
    lesson = models.ForeignKey(VideoLesson, verbose_name="Dars", on_delete=models.CASCADE, related_name="student_progress")
    is_completed = models.BooleanField("Ko'rildi / O'rganildi", default=False)
    completed_at = models.DateTimeField("Tugatilgan vaqt", null=True, blank=True)
    needs_review = models.BooleanField("Tushunmadim — qayta ko'rish kerak", default=False)

    class Meta:
        verbose_name = "Dars o'zlashtirish holati"
        verbose_name_plural = "Dars o'zlashtirish holatlari"
        constraints = [
            models.UniqueConstraint(fields=["student", "lesson"], name="unique_student_lesson_progress")
        ]

    def __str__(self):
        state = "O'rganildi" if self.is_completed else "Tushunmadi" if self.needs_review else "Kutilmoqda"
        return f"{self.student}: {self.lesson} ({state})"
