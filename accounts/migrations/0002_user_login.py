"""
Kirish email o'rniga login orqali.

Mavjud foydalanuvchilarga login email'ning '@' dan oldingi qismidan beriladi
(admin@markaz.uz → admin). Takrorlansa, oxiriga raqam qo'shiladi. Parollar o'zgarmaydi.
"""
import re

import django.db.models.functions.text
from django.db import migrations, models
from django.db.models import Q

import accounts.validators


def fill_logins(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    taken = set()
    for user in User.objects.order_by("id"):
        base = re.sub(r"[^a-z0-9_.-]", "", (user.email or "").split("@")[0].lower()) or "user"
        if len(base) < 3:
            base = f"{base}{user.pk:03d}"
        base = base[:45]
        login, n = base, 1
        while login in taken:
            n += 1
            login = f"{base}{n}"
        taken.add(login)
        user.login = login
        user.save(update_fields=["login"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.RemoveConstraint(model_name="user", name="user_email_ci_unique"),
        migrations.AddField(model_name="user", name="login", field=models.CharField(max_length=50, null=True)),
        migrations.RunPython(fill_logins, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user", name="login",
            field=models.CharField(
                "Login", max_length=50, unique=True, validators=[accounts.validators.login_validator],
                help_text="Lotin harflari, raqamlar va . _ - belgilari (3–50 ta)"),
        ),
        migrations.AlterField(model_name="user", name="email",
                              field=models.EmailField("Email", blank=True, max_length=254)),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower("login"), name="user_login_ci_unique"),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(django.db.models.functions.text.Lower("email"), condition=~Q(email=""),
                                               name="user_email_ci_unique"),
        ),
    ]
