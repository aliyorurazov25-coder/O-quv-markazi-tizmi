from django import template
from django.utils.html import format_html

register = template.Library()


@register.filter
def money(value):
    """1200000 → '1 200 000 so'm'"""
    try:
        n = int(value or 0)
    except (TypeError, ValueError):
        return value
    return f"{n:,}".replace(",", " ") + " so'm"


@register.filter
def status_tag(obj):
    """Enrollment/Attendance holati uchun rangli belgi."""
    status = getattr(obj, "status", obj)
    label = obj.get_status_display() if hasattr(obj, "get_status_display") else status
    return format_html('<span class="tag tag-{}">{}</span>', status, label)


@register.simple_tag(takes_context=True)
def query(context, **kwargs):
    """Joriy GET parametrlarini saqlab, ba'zilarini almashtiradi (sahifalash/filtrlar uchun)."""
    params = context["request"].GET.copy()
    for k, v in kwargs.items():
        if v in (None, ""):
            params.pop(k, None)
        else:
            params[k] = v
    return "?" + params.urlencode() if params else "?"


@register.filter
def get_item(d, key):
    return d.get(key) if d else None
