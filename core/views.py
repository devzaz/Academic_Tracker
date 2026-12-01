from django.shortcuts import render
from django.http import HttpResponse, Http404
from django.contrib.auth.views import LoginView
from django.contrib.auth.decorators import login_required
from functools import wraps
from django.contrib import messages

from django.shortcuts import render, redirect, get_object_or_404
from urllib3 import request
from .models import (
    Semester, 
    Course,
    ClassSession, 
    CourseMark, 
    StoredFile, 
    Folder, 
    FileCategory,
    Assessment,
    CalendarEvent,
    User,
    ShareLink
    )

from .forms import (
    SemesterForm, 
    CourseForm,
    ClassSessionForm, 
    CourseMarkForm, 
    FileUploadForm, 
    FolderForm,
    AssessmentForm,
    CalendarEventForm,
    SignupForm
    )

from datetime import date, timedelta
from django.db.models import Q, Count

from .utils import (
    attendance_summary, 
    missable_classes, 
    get_general_category,
    create_folder_zip,
    get_current_semester,
    get_semester_courses,
    semester_is_locked,
    build_calendar_events
    )

from django.utils import timezone

from django.http import JsonResponse
from django.views.decorators.http import require_POST

#for sharing files
import zipfile
from django.core.files.base import ContentFile
from io import BytesIO


def require_writable_semester(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        semester = get_current_semester(request)
        if semester_is_locked(semester):
            messages.error(request, "This semester is locked and read-only.")
            return redirect(request.META.get("HTTP_REFERER") or "dashboard")
        request.current_semester = semester
        return view_func(request, *args, **kwargs)
    return wrapped


class UserLoginView(LoginView):
    template_name = 'auth/login.html'



class UserLoginView(LoginView):
    template_name = 'auth/login.html'

    def form_valid(self, form):
        user = form.get_user()
        if not user.is_approved:
            return render(
                self.request,
                'auth/pending.html'
            )
        return super().form_valid(form)



@login_required
def approve_user(request, user_id):
    if request.user.is_superuser:
        user = User.objects.get(id=user_id)
        user.is_approved = True
        user.save()
    return redirect('approve_users')


@login_required
def dashboard(request):
    active_semester = get_current_semester(request)
    if not active_semester:
        return render(
            request,
            "dashboard.html",
            {
                "current_semester": None,
                "course_data": [],
                "overall_percentage": 0,
                "semester_courses": 0,
            },
        )
    # courses = Course.objects.filter(
    #         user=request.user,
    #         semester=active_semester
    #     )
    courses = get_semester_courses(request.user, active_semester)

    total_attended = 0
    total_effective = 0
    course_data = []

    for course in courses:
        summary = attendance_summary(course)

        total_attended += summary['attended']
        total_effective += summary['total_effective']

        course_data.append({
            'course': course,
            'percentage': summary['percentage'],
            'attended': summary['attended'],
            'total': summary['total_effective'],
            'warning': summary['percentage'] < 75
        })

    overall_percentage = (
        (total_attended / total_effective) * 100
        if total_effective > 0 else 0
    )

    # Active semester summary
    # active_semester = get_active_semester(request.user)

    semester_courses = (
        courses.count()
        if active_semester else 0
    )

    return render(request, 'dashboard.html', {
        'overall_percentage': round(overall_percentage, 2),
        'course_data': course_data,
        'current_semester': active_semester,
        'semester_courses': semester_courses
    })
    return render(request, 'dashboard.html')


def signup(request):
    form = SignupForm(request.POST or None)

    if form.is_valid():
        user = form.save(commit=False)
        user.is_active = True
        user.is_approved = False
        user.save()
        return render(request, 'auth/pending.html')

    return render(request, 'auth/signup.html', {'form': form})



@login_required
def approve_users(request):
    if not request.user.is_superuser:
        return redirect('dashboard')

    users = User.objects.filter(is_approved=False)

    return render(request, 'admin/approve_users.html', {
        'users': users
    })



@login_required
def semester_list(request):
    semesters = Semester.objects.filter(user=request.user)
    context ={
        'semesters':semesters,
        'today': timezone.localdate(),
    }
    return render(request, 'semester/list.html', context)


@login_required
@require_POST
def semester_switch(request):
    semester = get_object_or_404(
        Semester,
        pk=request.POST.get("semester_id"),
        user=request.user,
    )
    request.session["selected_semester_id"] = semester.pk
    return redirect(request.META.get("HTTP_REFERER") or "dashboard")


@login_required
@require_POST
def semester_lock(request, pk):
    semester = get_object_or_404(Semester, pk=pk, user=request.user)
    if not semester.is_locked:
        semester.is_locked = True
        semester.save(update_fields=["is_locked"])
        messages.success(request, f"{semester.name} is now locked.")
    return redirect("semester_list")

@login_required
def semester_create(request):
    form = SemesterForm(request.POST or None)
    if form.is_valid():
        semester = form.save(commit =False)
        semester.user = request.user
        semester.save()
        return redirect('semester_list')
    return render(request, 'semester/form.html', {'form': form})

@login_required
@require_POST
def semester_delete(request, pk):
    semester = get_object_or_404(Semester, pk=pk, user=request.user)
    if semester_is_locked(semester):
        messages.error(request, "Locked semesters cannot be deleted.")
        return redirect("semester_list")
    semester.delete()
    return redirect('semester_list')


@login_required
def course_list(request):
    active_semester = get_current_semester(request)

    if not active_semester:
        messages.warning(
            request,
            "Please create and activate a semester first."
        )
        return redirect("semester_list")

    # courses = Course.objects.filter(
    #     user=request.user,
    #     semester=active_semester
    # )
    courses = get_semester_courses(request.user, active_semester)

    return render(request, 'course/list.html', {'courses': courses})

@login_required
@require_writable_semester
def course_create(request):
    active_semester = request.current_semester

    if not active_semester:
        messages.error(
            request,
            "Create an active semester first."
        )
        return redirect("semester_list")

    form = CourseForm(request.POST or None)

    if form.is_valid():
        course = form.save(commit=False)

        course.user = request.user
        course.semester = active_semester

        course.save()

        return redirect('course_list')
    return render(request, 'course/form.html', {'form': form})


@login_required
@require_writable_semester
def course_delete(request, pk):
    semester = request.current_semester
    course = get_object_or_404(
        Course, pk=pk, user=request.user, semester=semester
    )
    course.delete()
    return redirect('course_list')


@login_required
@require_writable_semester
def plan_class(request):
    form = ClassSessionForm(request.POST or None)
    active_semester = request.current_semester

    if not active_semester:
        messages.error(
            request,
            "Please create and activate a semester first."
        )
        return redirect("semester_list")

    # form.fields["course"].queryset = Course.objects.filter(
    #     user=request.user,
    #     semester=active_semester
    # )

    form.fields["course"].queryset = get_semester_courses(request.user, active_semester)
    if form.is_valid():
        session = form.save(commit=False)
        session.user = request.user
        session.save()
        return redirect('tomorrow_classes')

    return render(request, 'class_session/form.html', {'form': form})


# @login_required
# def tomorrow_classes(request):
#     tomorrow = date.today() + timedelta(days=1)
#     sessions = ClassSession.objects.filter(
#         user=request.user,
#         date=tomorrow
#     )

#     return render(request, 'class_session/tomorrow.html', {
#         'sessions': sessions,
#         'tomorrow': tomorrow
#     })

@login_required
def tomorrow_classes(request):
    tomorrow = date.today() + timedelta(days=1)

    active_semester = get_current_semester(request)

    if not active_semester:
        messages.warning(
            request,
            "Please create and activate a semester first."
        )
        return redirect("semester_list")

    sessions = (
        ClassSession.objects
        .filter(
            user=request.user,
            date=tomorrow,
            status="planned",
            course__semester=active_semester,
        )
        .select_related("course")
        .order_by("start_time")
    )

    return render(request, "class_session/tomorrow.html", {
        "sessions": sessions,
        "tomorrow": tomorrow,
        "current_semester": active_semester,
    })

# @login_required
# def edit_class_session(request, pk):
#     session = get_object_or_404(ClassSession, pk=pk, user=request.user)

#     if session.status != 'planned':
#         return redirect('tomorrow_classes')

#     form = ClassSessionForm(request.POST or None, instance=session)
#     form.fields['course'].queryset = Course.objects.filter(user=request.user)

#     if form.is_valid():
#         form.save()
#         return redirect('tomorrow_classes')

#     return render(request, 'class_session/form.html', {'form': form})


@login_required
@require_writable_semester
def edit_class_session(request, pk):
    active_semester = request.current_semester

    if not active_semester:
        messages.error(
            request,
            "Please create and activate a semester first."
        )
        return redirect("semester_list")

    session = get_object_or_404(
        ClassSession,
        pk=pk,
        user=request.user,
        course__semester=active_semester,
    )

    if session.status != "planned":
        return redirect("tomorrow_classes")

    form = ClassSessionForm(request.POST or None, instance=session)

    # Only active semester courses
    # form.fields["course"].queryset = Course.objects.filter(
    #     user=request.user,
    #     semester=active_semester,
    # )
    form.fields["course"].queryset = get_semester_courses(request.user, active_semester)

    if form.is_valid():
        updated_session = form.save(commit=False)

        # Extra security check
        if updated_session.course.semester != active_semester:
            messages.error(
                request,
                "You cannot assign a class to another semester."
            )
            return redirect("tomorrow_classes")

        updated_session.save()

        return redirect("tomorrow_classes")

    return render(
        request,
        "class_session/form.html",
        {
            "form": form,
            "session": session,
            "current_semester": active_semester,
        },
    )


@login_required
def mark_attendance(request):
    today = date.today()

    active_semester = get_current_semester(request)

    if not active_semester:
        messages.warning(
            request,
            "Please activate a semester first."
        )
        return redirect("semester_list")

    sessions = (
        ClassSession.objects
        .filter(
            user=request.user,
            date__lte=today,
            status="planned",
            course__semester=active_semester,
        )
        .select_related("course")
        .order_by("-date", "-start_time")
    )

    context ={
        'sessions': sessions,
        'current_semester': active_semester,
    }
    return render(request, 'attendance/mark.html',context)


# @login_required
# def update_attendance_status(request, pk,status):
#     session = get_object_or_404(
#         ClassSession,
#         pk=pk,
#         user=request.user
#     )

#     if status in ['completed', 'cancelled', 'no_attendance']:
#         return redirect('mark_attendance')
    
#     session.status = status
#     session.save()

#     return redirect('mark_attendance')

@login_required
@require_writable_semester
def update_attendance_status(request, pk):
    if request.method != 'POST':
        return redirect('mark_attendance')

    status = request.POST.get('status')

    # if status not in ['completed', 'cancelled', 'no_attendance']:
    #     return redirect('mark_attendance')

    if status not in ['completed', 'absent', 'cancelled', 'no_attendance']:
        return redirect('mark_attendance')

    active_semester = request.current_semester

    session = get_object_or_404(
        ClassSession,
        pk=pk,
        user=request.user,
        status="planned",
        course__semester=active_semester,
    )

    session.status = status
    session.save()

    return redirect('mark_attendance')



@login_required
def course_attendance_stats(request):
    active_semester = get_current_semester(request)

    courses = Course.objects.filter(
        user=request.user,
        semester=active_semester
    )

    stats = []
    for course in courses:
        total_classes = ClassSession.objects.filter(
            course=course,
            status='completed'
        ).count()

        total_possible = ClassSession.objects.filter(
            course=course
        ).exclude(status__in=['cancelled', 'no_attendance']).count()

        percentage = (
            (total_classes / total_possible) * 100
            if total_possible > 0 else 0
        )

        stats.append({
            'course': course,
            'attended': total_classes,
            'total': total_possible,
            'percentage': round(percentage, 2)
        })

    return render(request, 'attendance/stats.html', {
        'stats': stats,
        'current_semester': active_semester,
    })


@login_required
def smart_attendance(request):
    active_semester = get_current_semester(request)

    courses = Course.objects.filter(
        user=request.user,
        semester=active_semester
    )

    data = []
    for course in courses:
        summary = attendance_summary(course)
        missable = missable_classes(course)

        data.append({
            'course': course,
            'summary': summary,
            'missable': missable,
            'warning': summary['percentage'] < 75
        })

    return render(request, 'attendance/smart.html', {
        'data': data,
        'current_semester': active_semester,
    })


@login_required
def marks_overview(request):
    active_semester = get_current_semester(request)
    courses = get_semester_courses(request.user, active_semester)
    
    data = []

    for course in courses:
        mark = CourseMark.objects.filter(
            user=request.user,
            course=course,
        ).first() or CourseMark(user=request.user, course=course)

        data.append({
            'course': course,
            'mark': mark
        })

    return render(request, "marks/overview.html", {
        "data": data,
        "current_semester": active_semester,
    })


@login_required
@require_writable_semester
def edit_marks(request, course_id):
    # course = get_object_or_404(
    #     Course,
    #     id=course_id,
    #     user=request.user
    # )
    active_semester = request.current_semester

    course = get_object_or_404(
        Course,
        id=course_id,
        user=request.user,
        semester=active_semester,
    )

    # Testing
    active_courses = get_semester_courses(request.user, active_semester)

    if not active_courses.exists():
        messages.info(
            request,
            "No courses found in the active semester."
        )

    mark, _ = CourseMark.objects.get_or_create(
        user=request.user,
        course=course
    )

    form = CourseMarkForm(request.POST or None, instance=mark)

    if form.is_valid():
        form.save()
        return redirect('marks_overview')

    return render(request, 'marks/form.html', {
        'form': form,
        'course': course
    })


# @login_required
# def file_hub(request):
#     categories = FileCategory.objects.filter(user=request.user)
#     folders = Folder.objects.filter(user=request.user)
#     files = StoredFile.objects.filter(user=request.user).order_by("-uploaded_at")

#     upload_form = FileUploadForm(request.POST or None, request.FILES or None)
#     upload_form.fields["folder"].queryset = folders
#     upload_form.fields["course"].queryset = Course.objects.filter(user=request.user)

#     if upload_form.is_valid():
#         obj = upload_form.save(commit=False)
#         obj.user = request.user
#         obj.original_name = obj.file.name
#         obj.size = obj.file.size
#         obj.save()
#         return redirect("file_hub")

#     return render(request, "files/hub.html", {
#         "categories": categories,
#         "folders": folders,
#         "files": files,
#         "upload_form": upload_form,
#     })

@login_required
def file_hub(request):
    categories = FileCategory.objects.filter(user=request.user)
    folders = Folder.objects.filter(user=request.user)

    category_id = request.GET.get("category")
    folders = Folder.objects.filter(user=request.user)
    if category_id:
        folders = folders.filter(category_id=category_id)

    return render(request, "files/hub.html", {
        "categories": categories,
        "folders": folders,
    })



@login_required
def folder_view(request, folder_id):
    folder = get_object_or_404(
        Folder,
        id=folder_id,
        user=request.user
    )

    current_semester = get_current_semester(request)
    files = StoredFile.objects.filter(
        user=request.user,
        folder=folder
    ).filter(
        Q(course__isnull=True) | Q(course__semester=current_semester)
    ).order_by("-uploaded_at")

    upload_form = FileUploadForm(request.POST or None, request.FILES or None)
    upload_form.fields["folder"].queryset = Folder.objects.filter(user=request.user)
    upload_form.fields["course"].queryset = get_semester_courses(
        request.user, current_semester
    )
    upload_form.fields["folder"].initial = folder

    if request.method == "POST" and semester_is_locked(current_semester):
        messages.error(request, "This semester is locked and read-only.")
        return redirect("folder_view", folder_id=folder.id)

    if upload_form.is_valid():
        obj = upload_form.save(commit=False)
        obj.user = request.user
        obj.original_name = obj.file.name
        obj.size = obj.file.size
        obj.display_name = (
            upload_form.cleaned_data.get("display_name")
            or obj.original_name
        )
        obj.folder = folder
        obj.save()
        return redirect("folder_view", folder_id=folder.id)

    return render(request, "files/folder.html", {
        "folder": folder,
        "files": files,
        "upload_form": upload_form,
    })



# @login_required
# def create_folder(request):
#     form = FolderForm(request.POST or None)
#     form.fields["category"].queryset = FileCategory.objects.filter(user=request.user)

#     if form.is_valid():
#         folder = form.save(commit=False)
#         folder.user = request.user
#         folder.save()
#         return redirect("file_hub")

#     return render(request, "files/create_folder.html", {"form": form})



@login_required
def create_folder(request):
    form = FolderForm(request.POST or None)

    if form.is_valid():
        folder = form.save(commit=False)
        folder.user = request.user

        if not folder.category:
            folder.category = get_general_category(request.user)

        folder.save()
        return redirect("file_hub")

    return render(request, "files/create_folder.html", {"form": form})



@login_required
def edit_folder(request, folder_id):
    folder = get_object_or_404(Folder, id=folder_id, user=request.user)

    form = FolderForm(request.POST or None, instance=folder)
    if form.is_valid():
        form.save()
        return redirect("file_hub")

    return render(request, "files/edit_folder.html", {
        "form": form,
        "folder": folder
    })


@login_required
@require_POST
def delete_file(request, file_id):
    file = get_object_or_404(
        StoredFile.objects.filter(
            Q(course__isnull=True)
            | Q(course__semester=get_current_semester(request))
        ),
        id=file_id,
        user=request.user,
    )
    if file.course and semester_is_locked(file.course.semester):
        messages.error(request, "Files for a locked semester cannot be deleted.")
        if file.folder_id:
            return redirect("folder_view", folder_id=file.folder_id)
        return redirect("file_hub")
    file.file.delete(save=False)  # deletes from R2
    file.delete()
    return redirect(request.META.get("HTTP_REFERER", "file_hub"))


@login_required
def delete_folder(request, folder_id):
    folder = get_object_or_404(Folder, id=folder_id, user=request.user)

    for f in folder.files.all():
        f.file.delete(save=False)
        f.delete()

    folder.delete()
    return redirect("file_hub")


@login_required
@require_POST
def create_category_ajax(request):
    name = request.POST.get("name", "").strip()

    if not name:
        return JsonResponse({"error": "Category name required"}, status=400)

    category, created = FileCategory.objects.get_or_create(
        user=request.user,
        name=name
    )

    return JsonResponse({
        "id": category.id,
        "name": category.name
    })


@login_required
def semester_edit(request, pk):
    semester = get_object_or_404(
        Semester, pk=pk, user=request.user
    )
    if semester_is_locked(semester):
        messages.error(request, "Locked semesters cannot be edited.")
        return redirect("semester_list")
    form = SemesterForm(request.POST or None, instance=semester)

    if form.is_valid():
        form.save()
        return redirect('semester_list')

    return render(request, 'semester/form.html', {'form': form})


@login_required
@require_writable_semester
def course_edit(request, pk):
    active_semester = request.current_semester
    course = get_object_or_404(
        Course, pk=pk, user=request.user, semester=active_semester
    )
    form = CourseForm(request.POST or None, instance=course)

    if form.is_valid():
        form.save()
        return redirect('course_list')

    return render(request, 'course/form.html', {'form': form})


@login_required
@require_writable_semester
def assessment_edit(request, pk):
    # assessment = get_object_or_404(
    #     Assessment, pk=pk, user=request.user
    # )

    assessment = get_object_or_404(
        Assessment,
        pk=pk,
        user=request.user,
        course__semester=request.current_semester,
    )

    form = AssessmentForm(request.POST or None, instance=assessment)
    form.fields['course'].queryset = get_semester_courses(
        request.user, request.current_semester
    )

    if form.is_valid():
        form.save()
        return redirect('assessment_list')

    return render(request, 'assessment/form.html', {'form': form})


@login_required
@require_writable_semester
def assessment_delete(request, pk):
    assessment = get_object_or_404(
        Assessment, pk=pk, user=request.user,
        course__semester=request.current_semester,
    )
    assessment.delete()
    return redirect('assessment_list')


@login_required
def class_history_courses(request):
    courses = get_semester_courses(request.user, get_current_semester(request))
    return render(request, 'history/course_list.html', {
        'courses': courses
    })


@login_required
def class_history_detail(request, course_id):
    course = get_object_or_404(
        Course, id=course_id, user=request.user,
        semester=get_current_semester(request),
    )

    sessions = ClassSession.objects.filter(
        course=course
    ).order_by('-date', '-start_time')

    return render(request, 'history/course_detail.html', {
        'course': course,
        'sessions': sessions
    })


@login_required
@require_writable_semester
def assessment_create(request):
    form = AssessmentForm(request.POST or None)
    # form.fields['course'].queryset = Course.objects.filter(user=request.user)

    form.fields["course"].queryset = get_semester_courses(
        request.user, request.current_semester
    )

    if form.is_valid():
        assessment = form.save(commit=False)
        assessment.user = request.user
        assessment.save()
        return redirect('assessment_list')

    return render(request, 'assessment/form.html', {'form': form})


@login_required
def assessment_list(request):
    today = date.today()
    warning_date = today + timedelta(days=5)

    # assessments = Assessment.objects.filter(
    #     user=request.user
    # ).order_by('date')

    active_semester = get_current_semester(request)

    assessments = (
        Assessment.objects
        .filter(
            user=request.user,
            course__semester=active_semester
        )
        .select_related("course")
        .order_by("date")
    )

    data = []
    for a in assessments:
        data.append({
            'assessment': a,
            'warning': today <= a.date <= warning_date
        })

    return render(request, 'assessment/list.html', {
        'data': data,
        'current_semester': active_semester,
    })



# @login_required
# def academic_calendar(request):
#     events = []
#     active_semester = get_active_semester(request.user)

#     # 🟢 Classes

#     # for c in (
#     #      ClassSession.objects
#     # .filter(
#     #     user=request.user,
#     #     course__semester=active_semester
#     # )
#     # .select_related("course")
#     # ):
#     #     events.append({
#     #         'title': c.course.name,
#     #         'start': f"{c.date}T{c.start_time}",
#     #         'color': '#22c55e',
#     #         'extendedProps': {'type': 'class'}
#     #     })


#     for c in get_active_sessions(request.user):
#         events.append({
#             'title': c.course.name,
#             'start': f"{c.date}T{c.start_time}",
#             'color': '#22c55e',
#             'extendedProps': {'type': 'class'}
#         })

#     # 🔴 Exams
#     for a in Assessment.objects.filter(user=request.user, course__semester=active_semester):
#         events.append({
#             'title': f"{a.course.name} — {a.get_type_display()}",
#             'start': a.date.isoformat(),
#             'color': '#fca5a5',
#             'extendedProps': {'type': 'exam'}
#         })

#     # 🟡 Global + User Events
#     # custom_events = CalendarEvent.objects.filter(
#     #     Q(is_global=True) |
#     #     Q(user=request.user)
#     # )

#     # custom_events = CalendarEvent.objects.filter(
#     #     Q(is_global=True) |
#     #     Q(user=request.user)
#     # )

#     custom_events = CalendarEvent.objects.filter(

#         Q(is_global=True)

#         |

#         Q(
#             user=request.user,
#             semester=active_semester
#         )
#     )

#     for e in custom_events:
#         event = {
#             'title': e.title,
#             'start': e.start_date.isoformat(),
#             'color': '#800080',
#             'extendedProps': {'type': e.event_type}
#         }

#         if e.end_date:
#             event['end'] = (e.end_date + timedelta(days=1)).isoformat()

#         events.append(event)

#     return render(request, 'calendar/main.html', {'events': events})



# @login_required
# def add_calendar_event(request):
#     form = CalendarEventForm(request.POST or None)

#     if form.is_valid():
#         event = form.save(commit=False)
#         event.user = request.user
#         event.save()
#         return redirect('academic_calendar')

#     return render(request, 'calendar/form.html', {'form': form})



@login_required
def academic_calendar(request):
    events = build_calendar_events(request.user, get_current_semester(request))

    return render(
        request,
        "calendar/main.html",
        {
            "events": events,
            "current_semester": get_current_semester(request),
        }
    )


@login_required
@require_writable_semester
def add_calendar_event(request):
    form = CalendarEventForm(request.POST or None)

    if form.is_valid():
        event = form.save(commit=False)

        # if request.user.is_superuser:
        #     # admin can create global events
        #     event.is_global = True
        #     event.user = None
        
        # else:
        #     # normal user → personal event
        #     event.user = request.user
        #     event.is_global = False

        active_semester = request.current_semester

        if request.user.is_superuser:
            event.user = None
            event.is_global = True
            event.semester = None

        else:
            if not active_semester:
                messages.error(
                    request,
                    "Please activate a semester first."
                )
                return redirect("semester_list")

            event.user = request.user
            event.is_global = False
            event.semester = active_semester

        event.save()
        return redirect('academic_calendar')

    return render(request, 'calendar/form.html', {'form': form})


#sharing files system




@login_required
def share_file(request, file_id):
    file = get_object_or_404(
        StoredFile.objects.filter(
            Q(course__isnull=True)
            | Q(course__semester=get_current_semester(request))
        ),
        id=file_id,
        user=request.user
    )

    share, created = ShareLink.objects.get_or_create(
        file=file,
        user=request.user
    )

    return render(request, "files/share_link.html", {
        "share_url": request.build_absolute_uri(
            f"/share/{share.token}/"
        )
    })



@login_required
def share_folder(request, folder_id):
    folder = get_object_or_404(
        Folder,
        id=folder_id,
        user=request.user
    )

    share, created = ShareLink.objects.get_or_create(
        folder=folder,
        user=request.user
    )

    # 🔥 ENSURE ZIP ALWAYS EXISTS
    if not share.zip_file:
        zip_content = create_folder_zip(folder)
        share.zip_file.save(
            f"{folder.name}.zip",
            zip_content,
            save=True
        )

    return render(request, "files/share_link.html", {
        "share_url": request.build_absolute_uri(
            f"/share/{share.token}/"
        )
    })




# def public_share(request, token):
#     share = get_object_or_404(
#         ShareLink,
#         token=token,
#         is_active=True
#     )

#     if share.is_expired():
#         return HttpResponse("Link expired", status=410)

#     if share.file and share.file.file:
#         return redirect(share.file.file.url)

#     if share.zip_file and share.zip_file.name:
#         return redirect(share.zip_file.url)

#     return HttpResponse("Invalid or incomplete share", status=404)

# def public_share(request, token):
#     share = get_object_or_404(
#         ShareLink,
#         token=token
#     )

#     if not share.is_active:
#         return HttpResponse(
#             "This shared link has been disabled. "
#             "The file will be cleaned automatically.",
#             status=410
#         )

#     if share.is_expired():
#         return HttpResponse("Link expired", status=410)

#     if share.file and share.file.file:
#         return redirect(share.file.file.url)

#     if share.zip_file:
#         return redirect(share.zip_file.url)

#     return HttpResponse("Invalid share", status=404)

def public_share(request, token):
    share = get_object_or_404(
        ShareLink,
        token=token
    )

    # 🔒 Deactivated link → 404 page
    if not share.is_active:
        raise Http404

    # ⏰ Expired link → 404 page
    if share.is_expired():
        raise Http404

    # 📄 File share
    if share.file and share.file.file:
        return redirect(share.file.file.url)

    # 📦 Folder ZIP share
    if share.zip_file:
        return redirect(share.zip_file.url)

    # ❌ Anything else → 404 page
    raise Http404


@login_required
def my_shared_links(request):
    shares = ShareLink.objects.filter(user=request.user)

    return render(request, "files/my_shares.html", {
        "shares": shares
    })


@login_required
def disable_share(request, share_id):
    share = get_object_or_404(
        ShareLink,
        id=share_id,
        user=request.user
    )

    share.mark_inactive()

    return redirect("my_shared_links")


@login_required
def admin_shared_links(request):
    if not request.user.is_superuser:
        return redirect("dashboard")

    shares = ShareLink.objects.all().order_by("-created_at")

    return render(request, "admin/shared_links.html", {
        "shares": shares
    })



@login_required
def admin_cleanup_share(request, share_id):
    if not request.user.is_superuser:
        return redirect("dashboard")

    share = get_object_or_404(ShareLink, id=share_id)
    share.cleanup_zip()

    return redirect("admin_shared_links")

