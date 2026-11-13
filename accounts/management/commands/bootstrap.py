import os

from django.core.management.base import BaseCommand

from accounts.models import User


class Command(BaseCommand):
    help = "Birinchi ishga tushirish: admin bo'lmasa, .env dagi ADMIN_LOGIN/ADMIN_PASSWORD bilan yaratadi."

    def handle(self, *args, **options):
        if User.objects.filter(role=User.Role.ADMIN).exists():
            return
        login = os.environ.get("ADMIN_LOGIN", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "admin123")
        User.objects.create_superuser(login=login, password=password, full_name="Administrator",
                                      must_change_password=True)
        self.stdout.write(self.style.WARNING(
            f"Admin yaratildi: login {login} / parol {password}\n"
            "Birinchi kirishda parolni almashtirish talab qilinadi."))
