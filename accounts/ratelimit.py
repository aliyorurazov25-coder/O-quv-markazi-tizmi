"""
Kirish urinishlarini cheklash.

Oldingi versiyadagi xato: muvaffaqiyatli kirishlar ham sanalardi va kalit faqat IP edi —
bitta Wi-Fi dagi butun markaz bloklanib qolardi.

Endi:
  * faqat MUVAFFAQIYATSIZ urinishlar sanaladi;
  * asosiy kalit — (IP, login) juftligi: boshqa odamning xatosi sizni bloklamaydi;
  * IP bo'yicha umumiy chegara ancha yuqori (ko'plab akkauntlarni terib chiqishga qarshi);
  * muvaffaqiyatli kirish shu login uchun hisoblagichni nolga tushiradi.
"""
import hashlib
import time

from django.conf import settings
from django.core.cache import cache


def client_ip(request) -> str:
    if settings.TRUST_PROXY:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "0.0.0.0")


def _key(*parts) -> str:
    raw = "|".join(p.lower() for p in parts)
    return "login-fail:" + hashlib.sha256(raw.encode()).hexdigest()


def _window() -> int:
    return settings.LOGIN_LOCKOUT_MINUTES * 60


def _bump(key: str) -> None:
    entry = cache.get(key) or {"count": 0, "since": time.time()}
    entry["count"] += 1
    remaining = max(1, int(entry["since"] + _window() - time.time()))
    cache.set(key, entry, remaining)


def _locked_for(key: str, limit: int) -> int:
    entry = cache.get(key)
    if entry and entry["count"] >= limit:
        return max(1, int(entry["since"] + _window() - time.time()))
    return 0


def locked_seconds(request, login: str) -> int:
    """Bloklangan bo'lsa — qolgan soniyalar, aks holda 0."""
    ip = client_ip(request)
    return max(
        _locked_for(_key(ip, login), settings.LOGIN_MAX_FAILURES),
        _locked_for(_key(ip), settings.LOGIN_MAX_FAILURES_PER_IP),
    )


def register_failure(request, login: str) -> None:
    ip = client_ip(request)
    _bump(_key(ip, login))
    _bump(_key(ip))


def reset(request, login: str) -> None:
    cache.delete(_key(client_ip(request), login))


def hit(request, scope: str, limit: int, window_seconds: int) -> bool:
    """Umumiy cheklov (masalan, ro'yxatdan o'tish). Chegaradan oshsa True."""
    key = _key(scope, client_ip(request))
    entry = cache.get(key) or {"count": 0, "since": time.time()}
    entry["count"] += 1
    cache.set(key, entry, max(1, int(entry["since"] + window_seconds - time.time())))
    return entry["count"] > limit
