import os

from django.core.management.base import BaseCommand

from accounts.models import User


class Command(BaseCommand):
    help = "Birinchi ishga tushirish: admin bo'lmasa, .env dagi ADMIN_EMAIL/ADMIN_PASSWORD bilan yaratadi."

    def handle(self, *args, **options):
        if User.objects.filter(role=User.Role.ADMIN).exists():
            return
        email = os.environ.get("ADMIN_EMAIL", "admin@markaz.uz")
        password = os.environ.get("ADMIN_PASSWORD", "admin123")
        User.objects.create_superuser(email=email, password=password, full_name="Administrator",
                                      must_change_password=True)
        self.stdout.write(self.style.WARNING(
            f"Admin yaratildi: {email} / {password}\n"
            "Birinchi kirishda parolni almashtirish talab qilinadi."))
