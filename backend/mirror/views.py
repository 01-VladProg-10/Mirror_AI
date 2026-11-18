from django.http import JsonResponse
from django.utils import timezone

WEEKDAYS = (
    "poniedziałek",
    "wtorek",
    "środa",
    "czwartek",
    "piątek",
    "sobota",
    "niedziela",
)

MONTHS = (
    "stycznia",
    "lutego",
    "marca",
    "kwietnia",
    "maja",
    "czerwca",
    "lipca",
    "sierpnia",
    "września",
    "października",
    "listopada",
    "grudnia",
)


def now(request):
    current = timezone.localtime()
    return JsonResponse(
        {
            "time": current.strftime("%H:%M"),
            "day": (
                f"{WEEKDAYS[current.weekday()]}, "
                f"{current.day} {MONTHS[current.month - 1]}"
            ),
        }
    )
