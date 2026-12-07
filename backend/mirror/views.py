from django.http import JsonResponse

from mirror.polish_time import polish_now


def now(request):
    current = polish_now()
    return JsonResponse({"time": current["time"], "day": current["day"]})
