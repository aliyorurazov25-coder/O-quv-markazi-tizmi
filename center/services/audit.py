import logging

from accounts.ratelimit import client_ip
from center.models import AuditLog

log = logging.getLogger("audit")


def audit(request, action: str, obj=None, description: str = "") -> None:
    """Muhim amalni audit jurnaliga yozadi (kim, qachon, nima, qaysi IP dan)."""
    actor = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    AuditLog.objects.create(
        actor=actor,
        action=action,
        object_type=obj._meta.model_name if obj is not None else "",
        object_id=str(obj.pk) if obj is not None else "",
        description=description[:500],
        ip=client_ip(request),
    )
    log.info("%s | %s | %s", actor, action, description)
