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


def polish_now() -> dict[str, str]:
    current = timezone.localtime()
    day = (
        f"{WEEKDAYS[current.weekday()]}, "
        f"{current.day} {MONTHS[current.month - 1]}"
    )
    clock = current.strftime("%H:%M")
    return {
        "time": clock,
        "day": day,
        "speech": f"Jest {clock}, {day}.",
    }
