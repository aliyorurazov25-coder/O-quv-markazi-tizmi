import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone


class Command(BaseCommand):
    help = "Ma'lumotlar bazasining zaxira nusxasini oladi (server ishlab turganda ham xavfsiz)."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=30, help="SQLite: nechta oxirgi nusxa saqlansin (standart: 30)")
        parser.add_argument("--dir", default=None,
                            help="Nusxalar papkasi. SQLite: standart backups/. "
                                 "SQL Server: standart — server sozlamasidagi zaxira papkasi")

    def handle(self, *args, keep, dir, **options):
        stamp = f"{timezone.localtime():%Y-%m-%d_%H-%M-%S}"
        if connection.vendor == "sqlite":
            self._sqlite(stamp, keep, Path(dir or settings.BASE_DIR / "backups"))
        elif connection.vendor == "microsoft":
            self._mssql(stamp, dir)
        else:
            raise CommandError(f"{connection.vendor} uchun zaxira qo'llab-quvvatlanmaydi")

    def _sqlite(self, stamp, keep, target_dir):
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"markaz_{stamp}.sqlite3"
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

    def _mssql(self, stamp, target_dir):
        name = settings.DATABASES["default"]["NAME"]
        with connection.cursor() as c:
            if not target_dir:
                # Fayl SQL Server xizmati tomonidan yoziladi — uning o'z zaxira papkasi eng ishonchli joy
                c.execute("SELECT CAST(SERVERPROPERTY('InstanceDefaultBackupPath') AS nvarchar(4000))")
                target_dir = c.fetchone()[0]
            target = str(target_dir).rstrip("\\/") + f"\\{name}_{stamp}.bak"
            safe_name = name.replace("]", "]]")
            # COPY_ONLY — boshqa zaxira jadvallarini buzmaydi; CHECKSUM — nusxa yaxlitligini tekshiradi
            c.execute(f"BACKUP DATABASE [{safe_name}] TO DISK = %s WITH COPY_ONLY, INIT, CHECKSUM", [target])
            try:
                while c.cursor.nextset():
                    pass
            except Exception:
                pass
        self.stdout.write(self.style.SUCCESS(f"Zaxira nusxa (SQL Server): {target}"))
        self.stdout.write("Tiklash: SSMS → Databases → Restore Database → Device → shu .bak fayl")
