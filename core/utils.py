from .models import ClassSession

from .models import FileCategory

from .models import Semester

from .models import Course

from .models import ClassSession

from datetime import timedelta
from django.db.models import Q

from .models import (
    CalendarEvent,
    Assessment,
)
from django.utils import timezone


CALENDAR_COLORS = {
    "class": "#22c55e",      # Green
    "exam": "#fca5a5",       # Light Red
    "holiday": "#800080",    # Deep Purple
    "event": "#3b82f6",      # Blue
}


def attendance_summary(course):
    session = ClassSession.objects.filter(course=course)

    attended = session.filter(status='completed').count()
    absent = session.filter(status='absent').count()
    ignored = session.filter(status__in=['cancelled', 'no_attendance']).count()
    planned = session.filter(status='planned').count()

    total_effective = attended + planned + absent

    percentage =(
        (attended / total_effective) * 100
        if total_effective > 0 else 0
    )

    return {
        'attended': attended,
        'planned': planned,
        'ignored': ignored,
        'absent': absent,
        'percentage': round(percentage, 2),
        'total_effective': total_effective
    }


def missable_classes(course, threshold=75):
    summary = attendance_summary(course)
    attended = summary['attended']
    planned = summary['planned']

    missable = 0

    for miss in range(planned+1):
        possible_total = attended + (planned - miss)
        if possible_total == 0:
            continue
    
        
        percentage = (attended/possible_total)*100

        if percentage >= threshold:
            missable =  miss
        else:
            break

    return missable

def get_general_category(user):
    category, _ = FileCategory.objects.get_or_create(
        user=user,
        name="General"
    )
    return category


#file sharing system

import zipfile
from io import BytesIO
from django.core.files.base import ContentFile

def create_folder_zip(folder):
    buffer = BytesIO()

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
        for f in folder.files.all():
            # 🔥 STORAGE-SAFE FILE READ
            f.file.open("rb")
            try:
                zipf.writestr(
                    f.display_name or f.original_name,
                    f.file.read()
                )
            finally:
                f.file.close()

    buffer.seek(0)
    return ContentFile(buffer.read())



def get_active_semester(user):
    """
    Returns the currently active semester
    for the given user.

    Returns None if no semester is active.
    """
    return (
        Semester.objects
        .filter(
            user=user,
            is_active=True
        )
        .order_by("-start_date")
        .first()
    )


def get_current_semester(request):
    """Return this user's selected semester, falling back to their active one."""
    selected_id = request.session.get("selected_semester_id")
    if selected_id:
        semester = Semester.objects.filter(
            user=request.user,
            pk=selected_id,
        ).first()
        if semester:
            return semester
        request.session.pop("selected_semester_id", None)
    return get_active_semester(request.user)


def semester_is_locked(semester):
    """A manually locked semester or one past its end date is read-only."""
    return bool(
        semester
        and (semester.is_locked or (
            semester.end_date and semester.end_date < timezone.localdate()
        ))
    )


def get_semester_courses(user, semester):
    if not semester:
        return Course.objects.none()
    return Course.objects.filter(user=user, semester=semester).order_by("course_code")



def get_active_courses(user):
    """
    Returns all courses belonging to the user's
    currently active semester.
    """

    active_semester = get_active_semester(user)

    if not active_semester:
        return Course.objects.none()

    return get_semester_courses(user, active_semester)


def get_active_sessions(user, semester=None):
    """
    Returns all class sessions belonging
    to the active semester.
    """

    active_semester = semester or get_active_semester(user)

    if not active_semester:
        return ClassSession.objects.none()

    return (
        ClassSession.objects
        .filter(
            user=user,
            course__semester=active_semester
        )
        .select_related("course")
    )



def build_calendar_events(user, semester=None):
    """
    Returns all calendar events for the user's active semester.
    Includes:
    - Classes
    - Assessments
    - Personal Events
    - Global Holidays/Events
    """

    events = []

    active_semester = semester or get_active_semester(user)

    # ============================================
    # Classes
    # ============================================

    if active_semester:

        classes = (
            get_active_sessions(user, active_semester)
            .order_by("date", "start_time")
        )

        for session in classes:

            events.append({
                "id": f"class-{session.id}",
                "title": f"{session.course.course_code} • {session.course.name}",
                "start": f"{session.date}T{session.start_time}",
                "allDay": False,
                "color": CALENDAR_COLORS["class"],

                "extendedProps": {
                    "type": "class",
                    "status": session.status,
                    "course": session.course.name,
                    "course_id": session.course.id,
                    "session_id": session.id,
                    "teacher": session.course.teacher_name,
                }
            })

        # ============================================
        # Assessments
        # ============================================

        assessments = (
            Assessment.objects
            .filter(
                user=user,
                course__semester=active_semester
            )
            .select_related("course")
            .order_by("date")
        )

        for assessment in assessments:

            events.append({
                "id": f"assessment-{assessment.id}",
                "title": f"{assessment.course.course_code} • {assessment.get_type_display()}",
                "start": assessment.date.isoformat(),
                "allDay": True,
                "color": CALENDAR_COLORS["exam"],

                "extendedProps": {
                    "type": "exam",
                    "course": assessment.course.name,
                    "course_id": assessment.course.id,
                    "assessment_id": assessment.id,
                    "exam_type": assessment.get_type_display(),
                }
            })

    # ============================================
    # Global + Personal Events
    # ============================================

    custom_events = CalendarEvent.objects.filter(
        Q(is_global=True) |
        Q(
            user=user,
            semester=active_semester
        )
    )

    for event in custom_events:

        calendar_event = {
            "id": f"event-{event.id}",
            "title": event.title,
            "start": event.start_date.isoformat(),
            "allDay": True,
            "color": CALENDAR_COLORS.get(
                event.event_type,
                CALENDAR_COLORS["event"]
            ),

            "extendedProps": {
                "type": event.event_type,
                "event_id": event.id,
                "is_global": event.is_global,
            }
        }

        # Multi-day event support
        if event.end_date:
            calendar_event["end"] = (
                event.end_date + timedelta(days=1)
            ).isoformat()

        events.append(calendar_event)

    return events
