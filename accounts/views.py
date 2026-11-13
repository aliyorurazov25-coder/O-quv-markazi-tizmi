import logging
import math

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LogoutView
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from center.services.audit import audit

from . import ratelimit
from .forms import LoginForm, PasswordChangeForm, ProfileForm, RegisterForm

log = logging.getLogger("accounts")


@sensitive_post_parameters("password")
@csrf_protect
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        wait = ratelimit.locked_seconds(request, email)
        if wait:
            form.add_error(None, f"Juda ko'p muvaffaqiyatsiz urinish. {math.ceil(wait / 60)} daqiqadan keyin qayta urinib ko'ring.")
        else:
            user = authenticate(request, email=email, password=form.cleaned_data["password"])
            if user is None:
                ratelimit.register_failure(request, email)
                log.warning("Muvaffaqiyatsiz kirish: %s (IP %s)", email, ratelimit.client_ip(request))
                form.add_error(None, "Email yoki parol noto'g'ri")
            else:
                ratelimit.reset(request, email)
                login(request, user)
                audit(request, "login", user, "Tizimga kirdi")
                return redirect(request.GET.get("next") if _safe_next(request) else "home")
    return render(request, "accounts/login.html", {"form": form, "allow_registration": settings.ALLOW_REGISTRATION})


def _safe_next(request):
    from django.utils.http import url_has_allowed_host_and_scheme

    nxt = request.GET.get("next")
    return bool(nxt) and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, request.is_secure())


@sensitive_post_parameters("password1", "password2")
@csrf_protect
@never_cache
def register_view(request):
    if not settings.ALLOW_REGISTRATION:
        messages.error(request, "Ro'yxatdan o'tish yopilgan. Administratorga murojaat qiling.")
        return redirect("accounts:login")
    if request.user.is_authenticated:
        return redirect("home")
    form = RegisterForm(request.POST or None)
    if request.method == "POST":
        if ratelimit.hit(request, "register", limit=10, window_seconds=3600):
            form.add_error(None, "Bu tarmoqdan juda ko'p ro'yxatdan o'tish urinishi bo'ldi. Keyinroq urinib ko'ring.")
        elif form.is_valid():
            user = form.save()
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            audit(request, "register", user, "O'quvchi o'zi ro'yxatdan o'tdi")
            messages.success(request, "Ro'yxatdan muvaffaqiyatli o'tdingiz!")
            return redirect("home")
    return render(request, "accounts/register.html", {"form": form})


@login_required
def profile_view(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Ma'lumotlar saqlandi")
        return redirect("accounts:profile")
    return render(request, "accounts/profile.html", {"form": form})


@sensitive_post_parameters()
@login_required
def password_change_view(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # Joriy sessiya saqlanadi, boshqa qurilmalardagi barcha sessiyalar bekor bo'ladi
        update_session_auth_hash(request, user)
        audit(request, "password_change", user, "Parolni almashtirdi")
        messages.success(request, "Parol yangilandi. Boshqa qurilmalardagi sessiyalar yopildi.")
        return redirect("home")
    return render(request, "accounts/password_change.html", {"form": form, "forced": request.user.must_change_password})


class AppLogoutView(LogoutView):
    pass
