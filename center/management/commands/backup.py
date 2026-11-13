import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = "Ma'lumotlar bazasining zaxira nusxasini oladi (server ishlab turganda ham xavfsiz)."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=30, help="Nechta oxirgi nusxa saqlansin (standart: 30)")
        parser.add_argument("--dir", default=str(settings.BASE_DIR / "backups"), help="Nusxalar papkasi")

    def handle(self, *args, keep, dir, **options):
        target_dir = Path(dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"markaz_{timezone.localtime():%Y-%m-%d_%H-%M-%S}.sqlite3"

        # SQLite online backup API — yozuvlar davom etayotgan bo'lsa ham izchil nusxa
        src = sqlite3.connect(settings.DATABASES["default"]["NAME"])
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        old = sorted(target_dir.glob("markaz_*.sqlite3"))[:-keep] if keep > 0 else []
        for f in old:
            f.unlink()
        self.stdout.write(self.style.SUCCESS(f"Zaxira nusxa: {target} ({target.stat().st_size // 1024} KB)"))
        if old:
            self.stdout.write(f"Eski nusxalar o'chirildi: {len(old)} ta")
