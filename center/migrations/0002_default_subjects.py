from django.db import migrations

DEFAULT_SUBJECTS = [
    "Matematika", "Fizika", "Kimyo", "Biologiya", "Ingliz tili", "Rus tili", "Koreys tili",
    "Ona tili va adabiyot", "Tarix", "Geografiya", "Informatika", "Dasturlash",
]


def create_subjects(apps, schema_editor):
    Subject = apps.get_model("center", "Subject")
    for name in DEFAULT_SUBJECTS:
        if not Subject.objects.filter(name__iexact=name).exists():
            Subject.objects.create(name=name)


class Migration(migrations.Migration):
    dependencies = [("center", "0001_initial")]
    operations = [migrations.RunPython(create_subjects, migrations.RunPython.noop)]
