from .utils import get_active_semester, get_current_semester, semester_is_locked


def semester_context(request):
    if not request.user.is_authenticated:
        return {
            "current_semester": None,
            "current_semester_is_locked": False,
            "active_semester": None,
        }

    current_semester = get_current_semester(request)
    return {
        "current_semester": current_semester,
        "current_semester_is_locked": semester_is_locked(current_semester),
        "active_semester": get_active_semester(request.user),
    }
