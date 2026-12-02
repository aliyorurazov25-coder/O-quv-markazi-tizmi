from django import forms
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.forms import LoginEmailMixin, PasswordPairMixin, PhoneFieldMixin, password_fields
from accounts.models import User

from .models import Course, Enrollment, Group, Payment, Subject, TeacherProfile, VideoLesson


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class TimeInput(forms.TimeInput):
    input_type = "time"


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["name", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = Subject.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Bunday fan allaqachon mavjud")
        return name


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = ["name", "subject", "description", "monthly_price", "duration_months", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(Q(is_active=True) | Q(pk=self.instance.subject_id))
        if self.instance.pk:
            self.fields["monthly_price"].help_text = (
                "Narx o'zgarishi faqat YANGI qabul qilinadigan o'quvchilarga ta'sir qiladi; "
                "mavjud a'zoliklar o'z narxini saqlaydi.")


class StudentForm(PhoneFieldMixin, LoginEmailMixin, PasswordPairMixin, forms.ModelForm):
    password1, password2 = password_fields(required=False)
    must_change_password = forms.BooleanField(
        label="Birinchi kirishda parolni almashtirishni talab qilish", required=False, initial=True)

    class Meta:
        model = User
        fields = ["full_name", "login", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.password_required = not self.instance.pk
        if not self.instance.pk:
            self.fields["password1"].label = "Parol"

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
            user.must_change_password = self.cleaned_data.get("must_change_password", False)
        if commit:
            user.save()
        return user


class TeacherForm(PhoneFieldMixin, LoginEmailMixin, PasswordPairMixin, forms.ModelForm):
    """O'qituvchi = tizimga kira oladigan foydalanuvchi + profil (fanlar)."""

    password1, password2 = password_fields(required=False)
    subjects = forms.ModelMultipleChoiceField(
        label="Fanlar", queryset=Subject.objects.filter(is_active=True), required=False,
        widget=forms.CheckboxSelectMultiple)
    bio = forms.CharField(label="Qisqacha ma'lumot", required=False, widget=forms.Textarea(attrs={"rows": 2}))

    class Meta:
        model = User
        fields = ["full_name", "login", "phone"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.password_required = not self.instance.pk
        profile = getattr(self.instance, "teacher_profile", None) if self.instance.pk else None
        if profile:
            # Nofaol qilingan fanlar ham ko'rinsin — aks holda saqlashda o'qituvchidan jimgina olib tashlanadi
            self.fields["subjects"].queryset = Subject.objects.filter(
                Q(is_active=True) | Q(pk__in=profile.subjects.values("pk"))).distinct()
            self.fields["subjects"].initial = list(profile.subjects.all())
            self.fields["bio"].initial = profile.bio

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.TEACHER
        if self.cleaned_data.get("password1"):
            user.set_password(self.cleaned_data["password1"])
            user.must_change_password = True
        user.save()
        profile, _ = TeacherProfile.objects.get_or_create(user=user)
        profile.bio = self.cleaned_data.get("bio", "")
        profile.save()
        profile.subjects.set(self.cleaned_data["subjects"])
        return user


class GroupForm(forms.ModelForm):
    days = forms.MultipleChoiceField(label="Dars kunlari", choices=Group.WEEKDAYS, required=False,
                                     widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Group
        fields = ["name", "course", "teacher", "days", "start_time", "end_time", "start_date", "capacity", "room"]
        widgets = {"start_date": DateInput(), "start_time": TimeInput(), "end_time": TimeInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].queryset = Course.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.course_id)).select_related("subject")
        # Joriy o'qituvchi (hatto nofaol bo'lsa ham) ro'yxatda qolsin — aks holda arxivdagi guruhni tahrirlab bo'lmaydi
        self.fields["teacher"].queryset = User.objects.filter(
            Q(role=User.Role.TEACHER, is_active=True) | Q(pk=self.instance.teacher_id))
        if self.instance.pk and self.instance.days:
            self.initial["days"] = [d for d in self.instance.days.split(",") if d]

    def clean_days(self):
        return ",".join(sorted(self.cleaned_data["days"]))

    def clean_capacity(self):
        cap = self.cleaned_data["capacity"]
        if self.instance.pk and cap < self.instance.active_count():
            raise forms.ValidationError(f"Guruhda hozir {self.instance.active_count()} ta faol o'quvchi bor — sig'im undan kam bo'lishi mumkin emas")
        return cap


class ApproveEnrollmentForm(forms.Form):
    monthly_price = forms.IntegerField(label="Oylik narx (so'm)", min_value=0,
                                       help_text="Chegirma berish uchun kamaytiring")


class AddStudentToGroupForm(forms.Form):
    student = forms.ModelChoiceField(label="O'quvchi", queryset=User.objects.none())
    monthly_price = forms.IntegerField(label="Oylik narx (so'm)", min_value=0, required=False,
                                       help_text="Bo'sh qoldirilsa — kurs narxi")

    def __init__(self, group, *args, **kwargs):
        super().__init__(*args, **kwargs)
        busy = group.enrollments.filter(status__in=["pending", "active"]).values("student_id")
        self.fields["student"].queryset = User.objects.filter(role=User.Role.STUDENT, is_active=True).exclude(pk__in=busy)


class EnrollStudentForm(forms.Form):
    group = forms.ModelChoiceField(label="Guruh", queryset=Group.objects.none())
    monthly_price = forms.IntegerField(label="Oylik narx (so'm)", min_value=0, required=False,
                                       help_text="Bo'sh qoldirilsa — kurs narxi olinadi")

    def __init__(self, student, *args, **kwargs):
        super().__init__(*args, **kwargs)
        busy_groups = student.enrollments.filter(status__in=["pending", "active"]).values("group_id")
        self.fields["group"].queryset = (
            Group.objects.filter(is_archived=False)
            .exclude(pk__in=busy_groups)
            .select_related("course__subject")
            .order_by("course__subject__name", "name")
        )


class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ["student", "group", "amount", "method", "paid_on", "note"]
        widgets = {"paid_on": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Nofaol (guruhdan chiqqan) o'quvchidan ham eski qarzini qabul qilish mumkin bo'lishi kerak
        self.fields["student"].queryset = User.objects.filter(role=User.Role.STUDENT).order_by("-is_active", "full_name")
        self.fields["student"].label_from_instance = lambda u: str(u) if u.is_active else f"{u} (nofaol)"
        self.fields["group"].queryset = Group.objects.select_related("course")
        self.fields["group"].help_text = "To'lov qaysi guruh uchun — qarz shu guruh bo'yicha kamayadi"
        self.fields["note"].widget.attrs["placeholder"] = "Masalan: Noyabr oyi uchun"

    def clean_paid_on(self):
        d = self.cleaned_data["paid_on"]
        if d > timezone.localdate():
            raise forms.ValidationError("To'lov sanasi kelajakda bo'lishi mumkin emas")
        return d

    def clean(self):
        data = super().clean()
        student, group = data.get("student"), data.get("group")
        if student and group and not Enrollment.objects.filter(
                student=student, group=group, status__in=["active", "finished", "pending"]).exists():
            self.add_error("group", "Bu o'quvchi ushbu guruhga a'zo emas")
        return data


class CancelPaymentForm(forms.Form):
    reason = forms.CharField(label="Bekor qilish sababi", max_length=255)


class VideoLessonForm(forms.ModelForm):
    class Meta:
        model = VideoLesson
        fields = ["subject", "course", "title", "video_url", "description", "duration_minutes", "order", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5}),
                   "video_url": forms.URLInput(attrs={"placeholder": "https://www.youtube.com/watch?v=..."})}
        help_texts = {"course": "Bo'sh qoldirilsa — fanning barcha kurslari o'quvchilariga ko'rinadi"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(Q(is_active=True) | Q(pk=self.instance.subject_id))
        self.fields["course"].queryset = Course.objects.select_related("subject").filter(
            Q(is_active=True) | Q(pk=self.instance.course_id))
        self.fields["course"].required = False

    def clean_video_url(self):
        url = self.cleaned_data["video_url"].strip()
        forms.URLField().clean(url)  # to'g'ri URL formati
        if not url.lower().startswith(("https://", "http://")):
            raise forms.ValidationError("Havola http:// yoki https:// bilan boshlanishi kerak")
        return url

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean(self):
        data = super().clean()
        subject, course = data.get("subject"), data.get("course")
        if subject and course and course.subject_id != subject.pk:
            self.add_error("course", "Tanlangan kurs boshqa fanga tegishli")
        return data
