from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """
    must_change_password=True bo'lgan foydalanuvchi (masalan, standart parolli admin yoki
    admin tomonidan parol berilgan o'quvchi) parolni almashtirmaguncha boshqa sahifaga o'ta olmaydi.
    """

    ALLOWED_PREFIXES = ("/static/", "/django-admin/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.must_change_password:
            allowed = {reverse("accounts:password_change"), reverse("accounts:logout")}
            if request.path not in allowed and not request.path.startswith(self.ALLOWED_PREFIXES):
                return redirect("accounts:password_change")
        return self.get_response(request)
