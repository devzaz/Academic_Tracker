from django.contrib import admin
from django.db.models import Q
from django.utils import timezone
from .models import (
    Semester, 
    Course, 
    ClassSession,
    FileCategory, 
    User,
    CalendarEvent,
    ShareLink,
)
from .utils import semester_is_locked


class SemesterLockAdminMixin:
    def get_readonly_fields(self, request, obj=None):
        if obj and semester_is_locked(obj):
            return tuple(field.name for field in obj._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj and semester_is_locked(obj):
            return False
        return super().has_delete_permission(request, obj)


class SemesterAdmin(SemesterLockAdminMixin, admin.ModelAdmin):
    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


class CourseAdmin(SemesterLockAdminMixin, admin.ModelAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            semester__is_locked=False
        ).filter(
            Q(semester__end_date__isnull=True)
            | Q(semester__end_date__gte=timezone.localdate())
        )

    def get_readonly_fields(self, request, obj=None):
        if obj and semester_is_locked(obj.semester):
            return tuple(field.name for field in obj._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj and semester_is_locked(obj.semester):
            return False
        return super().has_delete_permission(request, obj)

    def has_add_permission(self, request):
        writable_semesters = Semester.objects.filter(is_locked=False).filter(
            Q(end_date__isnull=True) | Q(end_date__gte=timezone.localdate())
        )
        return super().has_add_permission(request) and writable_semesters.exists()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "semester":
            kwargs["queryset"] = Semester.objects.filter(is_locked=False).filter(
                Q(end_date__isnull=True) | Q(end_date__gte=timezone.localdate())
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ClassSessionAdmin(SemesterLockAdminMixin, admin.ModelAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            course__semester__is_locked=False
        ).filter(
            Q(course__semester__end_date__isnull=True)
            | Q(course__semester__end_date__gte=timezone.localdate())
        )

    def get_readonly_fields(self, request, obj=None):
        if obj and semester_is_locked(obj.course.semester):
            return tuple(field.name for field in obj._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj and semester_is_locked(obj.course.semester):
            return False
        return super().has_delete_permission(request, obj)

    def has_add_permission(self, request):
        writable_semesters = Semester.objects.filter(is_locked=False).filter(
            Q(end_date__isnull=True) | Q(end_date__gte=timezone.localdate())
        )
        return super().has_add_permission(request) and writable_semesters.exists()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "course":
            kwargs["queryset"] = Course.objects.filter(
                semester__is_locked=False
            ).filter(
                Q(semester__end_date__isnull=True)
                | Q(semester__end_date__gte=timezone.localdate())
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


admin.site.register(ClassSession, ClassSessionAdmin)
admin.site.register(Course, CourseAdmin)
admin.site.register(FileCategory)
admin.site.register(Semester, SemesterAdmin)
admin.site.register(User)
admin.site.register(CalendarEvent)
admin.site.register(ShareLink)
