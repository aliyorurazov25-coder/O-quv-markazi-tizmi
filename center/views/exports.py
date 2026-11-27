"""Excel'da to'g'ri ochiladigan CSV eksport (UTF-8 BOM, ';' ajratgich)."""
import csv

from django.http import HttpResponse
from django.utils import timezone


def _response(name):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{name}_{timezone.localdate():%Y-%m-%d}.csv"'
    resp.write("﻿")
    return resp, csv.writer(resp, delimiter=";")


def payments_csv(qs):
    resp, w = _response("tolovlar")
    w.writerow(["Kvitansiya", "Sana", "O'quvchi", "Telefon", "Guruh", "Summa", "Usul", "Izoh", "Qabul qildi",
                "Holat", "Bekor qilish sababi"])
    for p in qs.iterator():
        w.writerow([p.receipt_no, p.paid_on.strftime("%d.%m.%Y"), p.student.full_name, p.student.phone, p.group.name,
                    p.amount, p.get_method_display(), p.note, p.received_by or "",
                    "Bekor qilingan" if p.is_cancelled else "Amalda", p.cancel_reason])
    return resp


def debts_csv(rows):
    resp, w = _response("qarzdorlar")
    w.writerow(["O'quvchi", "Telefon", "Guruh", "Kurs", "Oylar", "To'lanishi kerak", "To'langan", "Qarz"])
    for b in rows:
        w.writerow([b.student.full_name, b.student.phone, b.group.name, b.group.course.name, b.months, b.due, b.paid, b.debt])
    return resp


def students_csv(students_list):
    resp, w = _response("oquvchilar")
    w.writerow(["F.I.Sh.", "Login", "Telefon", "Faol guruhlar", "Jami to'langan (so'm)", "Qarz (so'm)", "Holat", "Ro'yxatdan o'tgan sana"])
    for s in students_list:
        w.writerow([
            s.full_name,
            s.login,
            s.phone or "",
            getattr(s, "group_count", 0),
            getattr(s, "total_paid", 0) or 0,
            getattr(s, "debt", 0) or 0,
            "Faol" if s.is_active else "Nofaol",
            s.date_joined.strftime("%d.%m.%Y") if getattr(s, "date_joined", None) else "",
        ])
    return resp
