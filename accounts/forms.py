from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import PasswordChangeForm as DjangoPasswordChangeForm

from .models import User
from .validators import normalize_phone, phone_validator


class LoginForm(forms.Form):
    login = forms.CharField(label="Login", max_length=254,
                            widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True,
                                                          "autocapitalize": "none", "spellcheck": "false"}))
    password = forms.CharField(label="Parol", strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class PhoneFieldMixin:
    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data.get("phone", ""))
        if phone:
            phone_validator(phone)
        return phone


class LoginEmailMixin:
    """Login majburiy va takrorlanmas; email ixtiyoriy, lekin kiritilsa takrorlanmas."""

    def _others(self):
        qs = User.objects.all()
        return qs.exclude(pk=self.instance.pk) if self.instance and self.instance.pk else qs

    def clean_login(self):
        login = self.cleaned_data["login"].strip().lower()
        if self._others().filter(login__iexact=login).exists():
            raise forms.ValidationError("Bu login band. Boshqasini tanlang.")
        return login

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if email and self._others().filter(email__iexact=email).exists():
            raise forms.ValidationError("Bu email bilan foydalanuvchi allaqachon mavjud")
        return email


class PasswordPairMixin:
    """password1/password2 maydonlari: mos kelishi va Django parol qoidalari tekshiriladi."""

    password_required = True

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 or p2 or self.password_required:
            if not p1:
                self.add_error("password1", "Parolni kiriting")
            elif p1 != p2:
                self.add_error("password2", "Parollar mos kelmadi")
            else:
                user = self.instance if self.instance.pk else User(
                    login=data.get("login", ""), email=data.get("email", ""), full_name=data.get("full_name", ""))
                try:
                    password_validation.validate_password(p1, user)
                except forms.ValidationError as e:
                    self.add_error("password1", e)
        return data


def password_fields(required=True):
    label_suffix = "" if required else " (o'zgartirmaslik uchun bo'sh qoldiring)"
    return (
        forms.CharField(label="Parol" + label_suffix, required=False, strip=False,
                        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                        help_text=password_validation.password_validators_help_text_html() if required else ""),
        forms.CharField(label="Parolni takrorlang", required=False, strip=False,
                        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})),
    )


class RegisterForm(PhoneFieldMixin, LoginEmailMixin, PasswordPairMixin, forms.ModelForm):
    password1, password2 = password_fields()

    class Meta:
        model = User
        fields = ["full_name", "login", "phone", "email"]
        widgets = {"login": forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none"})}

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class ProfileForm(PhoneFieldMixin, LoginEmailMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["full_name", "phone", "email"]


class PasswordChangeForm(DjangoPasswordChangeForm):
    def save(self, commit=True):
        self.user.must_change_password = False
        return super().save(commit)
