"""Aylık Google API çağrı tavanı.

Her çağrıdan ÖNCE `reserve()` çağrılır; tavan doluysa çağrı yapılmaz.
Çağrı başarısız olsa bile hak düşülür (Google da çoğu hatalı isteği sayabilir).
"""

from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from ..models import ApiUsage


class QuotaExceeded(Exception):
    pass


def current_month() -> str:
    return timezone.localdate().strftime("%Y-%m")


def used_this_month() -> int:
    total = ApiUsage.objects.filter(month=current_month()).aggregate(t=Sum("count"))["t"]
    return total or 0


def limit() -> int:
    return settings.GOOGLE_MONTHLY_CALL_LIMIT


def remaining() -> int:
    return max(0, limit() - used_this_month())


def reserve(kind: str) -> None:
    """Bir çağrı hakkı ayırır; tavan doluysa QuotaExceeded fırlatır."""
    month = current_month()
    with transaction.atomic():
        row, _ = ApiUsage.objects.select_for_update().get_or_create(month=month, kind=kind)
        total = ApiUsage.objects.filter(month=month).aggregate(t=Sum("count"))["t"] or 0
        if total >= limit():
            raise QuotaExceeded(
                f"Bu ayın Google çağrı tavanı ({limit()}) doldu. "
                "GOOGLE_MONTHLY_CALL_LIMIT ayarını bilerek artırabilirsiniz."
            )
        ApiUsage.objects.filter(pk=row.pk).update(count=F("count") + 1)
