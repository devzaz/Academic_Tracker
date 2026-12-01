from datetime import date, time

from django.contrib.admin.sites import AdminSite
from django.test import RequestFactory
from django.test import TestCase
from django.urls import reverse

from .admin import ClassSessionAdmin, CourseAdmin, SemesterAdmin
from .models import ClassSession, Course, Semester, User
from .utils import get_active_semester, semester_is_locked


class ActiveSemesterTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="semester-test",
            email="semester-test@example.com",
            password="test-password",
            is_approved=True,
        )
        self.spring = Semester.objects.create(
            user=self.user,
            name="Spring",
            start_date=date(2026, 1, 1),
            is_active=True,
        )
        self.fall = Semester.objects.create(
            user=self.user,
            name="Fall",
            start_date=date(2026, 8, 1),
        )

    def test_saving_new_active_semester_deactivates_previous_one(self):
        self.fall.is_active = True
        self.fall.save()

        self.spring.refresh_from_db()
        self.assertFalse(self.spring.is_active)
        self.assertEqual(get_active_semester(self.user), self.fall)

    def test_switch_changes_view_context_without_changing_active_semester(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("semester_switch"),
            {"semester_id": self.fall.pk},
        )

        self.assertRedirects(response, reverse("dashboard"))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.context["current_semester"], self.fall)
        self.assertEqual(dashboard.context["active_semester"], self.spring)
        self.spring.refresh_from_db()
        self.assertTrue(self.spring.is_active)

    def test_locked_semester_rejects_attendance_changes(self):
        course = Course.objects.create(
            user=self.user,
            semester=self.spring,
            name="Test course",
            course_code="TST101",
            teacher_name="Teacher",
        )
        session = ClassSession.objects.create(
            user=self.user,
            course=course,
            date=date(2026, 1, 2),
            start_time=time(9, 0),
            status="planned",
        )
        self.spring.is_locked = True
        self.spring.save(update_fields=["is_locked"])
        self.client.force_login(self.user)

        self.client.post(
            reverse("update_attendance_status", args=[session.pk]),
            {"status": "completed"},
        )

        session.refresh_from_db()
        self.assertEqual(session.status, "planned")

    def test_past_end_date_locks_semester_and_renders_status(self):
        self.spring.end_date = date(2026, 1, 31)
        self.spring.save()
        self.assertTrue(semester_is_locked(self.spring))

        self.client.force_login(self.user)
        response = self.client.get(reverse("semester_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Locked")

    def test_admin_hides_locked_academic_rows_from_mutation_lists(self):
        course = Course.objects.create(
            user=self.user,
            semester=self.spring,
            name="Test course",
            course_code="TST101",
            teacher_name="Teacher",
        )
        session = ClassSession.objects.create(
            user=self.user,
            course=course,
            date=date(2026, 1, 2),
            start_time=time(9, 0),
            status="planned",
        )
        self.spring.is_locked = True
        self.spring.save(update_fields=["is_locked"])
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(
            username="admin-test",
            email="admin-test@example.com",
            password="test-password",
        )

        self.assertFalse(
            CourseAdmin(Course, AdminSite())
            .get_queryset(request)
            .filter(pk=course.pk)
            .exists()
        )
        self.assertFalse(
            ClassSessionAdmin(ClassSession, AdminSite())
            .get_queryset(request)
            .filter(pk=session.pk)
            .exists()
        )
        self.assertNotIn(
            "delete_selected",
            SemesterAdmin(Semester, AdminSite()).get_actions(request),
        )
