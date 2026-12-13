from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (Assignment, Attendance, AttendanceRecord, Book, BookIssue, Course, Department, Exam, Invoice, LeaveRequest, Mark,
                     Notice, Notification, Payment, Student, Submission, Teacher, Ticket, TimetableSlot, User)
from .utils import attendance_stats, grade_for, transcript


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", verbosity=0)

    def login(self, username):
        self.client.logout()
        self.assertTrue(self.client.login(username=username, password="password123"))


class SmokeTests(Base):
    def test_public_pages(self):
        for name in ("home", "login"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for role in ("student", "teacher"):
            self.assertEqual(self.client.get(reverse("register", args=[role])).status_code, 200)
        self.assertContains(self.client.get(reverse("home")), "Register as Student")

    def test_admin_pages(self):
        self.login("admin")
        names = ["dashboard", "hod_approvals", "notices", "notice_add", "calendar", "timetable", "my_courses", "library", "fees_manage", "invoice_bulk",
                 "book_issue", "issued_books", "leave_manage", "helpdesk_manage", "reports", "tools", "site_settings", "notifications", "profile", "search"]
        for n in names:
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)
        for key in ("department", "course", "teacher", "student", "room", "year", "slot", "event", "book"):
            self.assertEqual(self.client.get(reverse("crud_list", args=[key])).status_code, 200, key)
            self.assertEqual(self.client.get(reverse("crud_add", args=[key])).status_code, 200, key)
        for t in ("attendance", "fees", "departments"):
            self.assertEqual(self.client.get(reverse("reports"), {"type": t}).status_code, 200, t)
        course = Course.objects.get(code="CSE101")
        for tab in ("overview", "students", "attendance", "exams", "assignments", "materials"):
            self.assertEqual(self.client.get(reverse("course_detail", args=[course.pk]), {"tab": tab}).status_code, 200)
        s = Student.objects.get(user__username="student1")
        for n, a in (("student_detail", [s.pk]), ("report_card", [s.pk])):
            self.assertEqual(self.client.get(reverse(n, args=a)).status_code, 200, n)
        self.assertEqual(self.client.get(reverse("receipt", args=[Payment.objects.first().pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("search"), {"q": "Alan"}).status_code, 200)

    def test_teacher_pages(self):
        self.login("teacher1")
        for n in ("dashboard", "my_courses", "assignments", "timetable", "calendar", "notices", "notice_add", "library", "leave", "helpdesk", "profile", "notifications"):
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)
        t = Teacher.objects.get(user__username="teacher1")
        c = Course.objects.filter(teacher=t).first()
        for n in ("attendance_take", "exam_add", "assignment_add", "material_add"):
            self.assertEqual(self.client.get(reverse(n, args=[c.pk])).status_code, 200, n)
        e = c.exams.first()
        self.assertEqual(self.client.get(reverse("exam_marks", args=[e.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("assignment_detail", args=[c.assignments.first().pk])).status_code, 200)

    def test_student_pages(self):
        self.login("student1")
        for n in ("dashboard", "my_courses", "assignments", "timetable", "calendar", "notices", "library", "leave", "helpdesk", "profile", "notifications",
                  "my_attendance", "my_results", "my_fees"):
            self.assertEqual(self.client.get(reverse(n)).status_code, 200, n)
        s = Student.objects.get(user__username="student1")
        c = s.department.course_set.filter(semester=s.semester).first()
        self.assertEqual(self.client.get(reverse("course_detail", args=[c.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("report_card", args=[s.pk])).status_code, 200)

    def test_dashboard_content(self):
        self.login("student1")
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "Low attendance")           # seeded low attendance in CSE101
        self.assertContains(r, "Today")
        self.login("admin")
        self.assertContains(self.client.get(reverse("dashboard")), "Needs your attention")


class PermissionTests(Base):
    def test_role_isolation(self):
        self.login("student1")
        for n in ("hod_approvals", "fees_manage", "reports", "tools", "site_settings", "leave_manage"):
            self.assertRedirects(self.client.get(reverse(n)), reverse("dashboard"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("crud_list", args=["student"])).status_code, 302)
        c = Course.objects.get(code="CSE101")
        self.assertEqual(self.client.get(reverse("attendance_take", args=[c.pk])).status_code, 302)  # teacher/admin only
        self.client.logout()
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_teacher_cannot_touch_other_courses(self):
        self.login("teacher2")  # teaches in CSE too, but find a course that is not theirs
        t2 = Teacher.objects.get(user__username="teacher2")
        other = Course.objects.exclude(teacher=t2).first()
        self.assertEqual(self.client.get(reverse("attendance_take", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("course_detail", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("exam_add", args=[other.pk])).status_code, 404)

    def test_student_cannot_open_other_departments_course(self):
        self.login("student1")  # CSE sem 1
        eee = Course.objects.filter(department__code="EEE").first()
        self.assertEqual(self.client.get(reverse("course_detail", args=[eee.pk])).status_code, 404)
        other = Student.objects.get(user__username="student10")
        self.assertEqual(self.client.get(reverse("report_card", args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("student_detail", args=[other.pk])).status_code, 404)

    def test_receipt_privacy(self):
        p = Payment.objects.filter(invoice__student__user__username="student1").first()
        self.login("student2")
        self.assertEqual(self.client.get(reverse("receipt", args=[p.pk])).status_code, 404)
        self.login("student1")
        self.assertEqual(self.client.get(reverse("receipt", args=[p.pk])).status_code, 200)


class RegistrationTests(Base):
    def reg_student(self, username="newbie", pw="Str0ng-pass-99"):
        return self.client.post(reverse("register", args=["student"]), {
            "first_name": "New", "last_name": "Student", "username": username, "email": "n@x.com", "password": pw, "confirm_password": pw,
            "department": Department.objects.get(code="CSE").pk, "semester": 1, "gender": "F", "address": "x"})

    def test_register_approve_login(self):
        self.assertRedirects(self.reg_student(), reverse("login"))
        u = User.objects.get(username="newbie")
        self.assertEqual((u.role, u.approval_status), (User.STUDENT, User.PENDING))
        r = self.client.post(reverse("login"), {"username": "newbie", "password": "Str0ng-pass-99"})
        self.assertContains(r, "waiting for administrator approval")
        self.login("admin")
        self.assertContains(self.client.get(reverse("hod_approvals")), "newbie")
        self.client.post(reverse("hod_approvals"), {"pk": u.pk, "action": "approve"})
        self.assertTrue(Notification.objects.filter(user=u, title__startswith="Welcome").exists())
        self.client.logout()
        r = self.client.post(reverse("login"), {"username": "newbie", "password": "Str0ng-pass-99"})
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)

    def test_rejected_and_unapproved_not_counted(self):
        self.reg_student("nope")
        u = User.objects.get(username="nope")
        self.assertNotIn(u.student, Student.objects.approved())
        self.login("admin")
        self.client.post(reverse("hod_approvals"), {"pk": u.pk, "action": "reject"})
        self.client.logout()
        self.assertContains(self.client.post(reverse("login"), {"username": "nope", "password": "Str0ng-pass-99"}), "rejected")

    def test_validation(self):
        r = self.client.post(reverse("register", args=["teacher"]), {
            "first_name": "T", "last_name": "E", "username": "teacher1", "email": "t@x.com", "password": "Str0ng-pass-99", "confirm_password": "other",
            "department": Department.objects.first().pk, "designation": "Lecturer"})
        self.assertContains(r, "already taken")
        self.assertContains(r, "Passwords do not match")

    def test_only_admin_can_approve(self):
        self.reg_student()
        u = User.objects.get(username="newbie")
        self.login("student1")
        self.client.post(reverse("hod_approvals"), {"pk": u.pk, "action": "approve"})
        u.refresh_from_db()
        self.assertEqual(u.approval_status, User.PENDING)


class AcademicFlowTests(Base):
    def setUp(self):
        self.course = Course.objects.get(code="CSE101")
        self.teacher = self.course.teacher
        self.students = list(self.course.students())

    def test_take_and_update_attendance(self):
        self.login(self.teacher.user.username)
        day = timezone.localdate() - timedelta(days=1)
        data = {"date": str(day)}
        for s in self.students:
            data[f"status_{s.pk}"] = "P"
        data[f"status_{self.students[0].pk}"] = "A"
        self.client.post(reverse("attendance_take", args=[self.course.pk]), data)
        att = Attendance.objects.get(course=self.course, date=day)
        self.assertEqual(att.records.filter(status="A").count(), 1)
        data[f"status_{self.students[0].pk}"] = "L"          # update
        self.client.post(reverse("attendance_take", args=[self.course.pk]), data)
        self.assertEqual(att.records.filter(status="A").count(), 0)
        self.assertEqual(att.records.get(student=self.students[0]).status, "L")

    def test_future_attendance_rejected(self):
        self.login(self.teacher.user.username)
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.client.post(reverse("attendance_take", args=[self.course.pk]), {"date": str(tomorrow)})
        self.assertFalse(Attendance.objects.filter(course=self.course, date=tomorrow).exists())

    def test_low_attendance_warning(self):
        s1 = Student.objects.get(user__username="student1")
        self.assertLess(attendance_stats(s1, self.course)["percent"], 75)
        self.login(self.teacher.user.username)
        day = timezone.localdate()
        data = {"date": str(day), **{f"status_{s.pk}": "A" for s in self.students}}
        self.client.post(reverse("attendance_take", args=[self.course.pk]), data)
        self.assertTrue(Notification.objects.filter(user=s1.user, title__startswith="Low attendance").count() >= 2)

    def test_marks_publish_and_student_sees_results(self):
        self.login(self.teacher.user.username)
        exam = self.course.exams.get(title="Final Exam")
        s1 = Student.objects.get(user__username="student1")
        bad = self.client.post(reverse("exam_marks", args=[exam.pk]), {f"marks_{s1.pk}": "150"})      # above max
        self.assertEqual(bad.status_code, 200)
        self.assertFalse(Mark.objects.filter(exam=exam).exists())
        self.client.post(reverse("exam_marks", args=[exam.pk]), {f"marks_{s.pk}": "80" for s in self.students} | {"publish": "1"})
        exam.refresh_from_db()
        self.assertTrue(exam.results_published)
        self.assertEqual(Mark.objects.filter(exam=exam).count(), len(self.students))
        self.assertTrue(Notification.objects.filter(user=s1.user, title__contains="Results published").exists())
        self.login("student1")
        self.assertContains(self.client.get(reverse("my_results")), "CSE101")

    def test_unpublished_results_hidden(self):
        exam = self.course.exams.get(title="Final Exam")
        s1 = Student.objects.get(user__username="student1")
        Mark.objects.create(exam=exam, student=s1, marks=99)
        rows, _ = transcript(s1)
        self.assertEqual(sum(len(r["marks"]) for r in rows), 6)       # 3 courses x (quiz + midterm); the final is unpublished
        rows_all, _ = transcript(s1, published_only=False)
        self.assertEqual(sum(len(r["marks"]) for r in rows_all), 7)

    def test_grade_scale_and_cgpa(self):
        self.assertEqual(grade_for(95), ("A", 4.0))
        self.assertEqual(grade_for(77), ("B", 3.0))
        self.assertEqual(grade_for(49.9), ("F", 0.0))
        s1 = Student.objects.get(user__username="student1")
        rows, cgpa = transcript(s1)
        self.assertTrue(rows and 0 < cgpa <= 4)

    def test_assignment_submit_grade_flow(self):
        self.login(self.teacher.user.username)
        due = (timezone.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        r = self.client.post(reverse("assignment_add", args=[self.course.pk]), {"title": "Lab Report", "description": "Write it", "due_at": due, "max_marks": 10})
        self.assertEqual(r.status_code, 302)
        a = Assignment.objects.get(title="Lab Report")
        s1 = Student.objects.get(user__username="student1")
        self.assertTrue(Notification.objects.filter(user=s1.user, title__contains="Lab Report").exists())
        self.login("student1")
        self.client.post(reverse("assignment_detail", args=[a.pk]), {"text": "My report", "file": SimpleUploadedFile("r.txt", b"hello")})
        sub = Submission.objects.get(assignment=a, student=s1)
        self.assertFalse(sub.is_late)
        self.client.post(reverse("assignment_detail", args=[a.pk]), {"text": ""})  # empty -> rejected, original kept (has file)
        self.login(self.teacher.user.username)
        self.client.post(reverse("assignment_detail", args=[a.pk]), {f"marks_{s1.pk}": "8.5", f"feedback_{s1.pk}": "Nice"})
        sub.refresh_from_db()
        self.assertEqual((sub.marks, sub.feedback), (8.5, "Nice"))
        self.client.post(reverse("assignment_detail", args=[a.pk]), {f"marks_{s1.pk}": "99"})   # above max, ignored
        sub.refresh_from_db()
        self.assertEqual(sub.marks, 8.5)
        self.login("student1")
        self.client.post(reverse("assignment_detail", args=[a.pk]), {"text": "changed"})          # graded -> locked
        sub.refresh_from_db()
        self.assertEqual(sub.text, "My report")

    def test_late_submission_flag(self):
        a = Assignment.objects.filter(course=self.course, due_at__lt=timezone.now()).first()
        Submission.objects.filter(assignment=a).delete()
        self.login("student1")
        self.client.post(reverse("assignment_detail", args=[a.pk]), {"text": "late answer"})
        self.assertTrue(Submission.objects.get(assignment=a, student__user__username="student1").is_late)

    def test_timetable_clash_detection(self):
        slot = TimetableSlot.objects.filter(course=self.course).first()
        clash = TimetableSlot(course=self.course, weekday=slot.weekday, start_time=slot.start_time, end_time=slot.end_time, room=slot.room)
        with self.assertRaises(ValidationError):
            clash.full_clean()
        other_dept_course = Course.objects.filter(department__code="BBA").first()
        teacher_clash = TimetableSlot(course=Course.objects.filter(teacher=self.teacher).exclude(pk=self.course.pk).first(), weekday=slot.weekday,
                                      start_time=slot.start_time, end_time=slot.end_time)
        with self.assertRaises(ValidationError):
            teacher_clash.full_clean()
        bad_time = TimetableSlot(course=other_dept_course, weekday=0, start_time=slot.end_time, end_time=slot.start_time)
        with self.assertRaises(ValidationError):
            bad_time.full_clean()

    def test_course_notice_reaches_only_class(self):
        self.login(self.teacher.user.username)
        before = Notification.objects.count()
        self.client.post(reverse("notice_add"), {"course": self.course.pk, "title": "Quiz tomorrow", "body": "Revise chapter 3", "priority": "important"})
        n = Notice.objects.get(title="Quiz tomorrow")
        self.assertEqual((n.audience, n.department_id), ("students", self.course.department_id))
        self.assertEqual(Notification.objects.count() - before, len(self.students))
        self.login("student1")
        self.assertContains(self.client.get(reverse("notices")), "Quiz tomorrow")
        self.login("student10")  # different department
        self.assertNotContains(self.client.get(reverse("notices")), "Quiz tomorrow")

    def test_student_cannot_post_notice(self):
        self.login("student1")
        self.client.post(reverse("notice_add"), {"title": "x", "body": "y"})
        self.assertFalse(Notice.objects.filter(title="x").exists())


class OperationsTests(Base):
    def test_payment_flow(self):
        self.login("admin")
        s = Student.objects.get(user__username="student2")
        inv = Invoice.objects.filter(student=s, title__startswith="Tuition").first()
        before = inv.balance
        self.assertGreater(before, 0)
        r = self.client.post(reverse("payment_add", args=[inv.pk]), {"amount": str(before + 1), "method": "cash", "paid_on": str(timezone.localdate())})
        self.assertEqual(r.status_code, 200)                      # exceeds balance -> form error
        r = self.client.post(reverse("payment_add", args=[inv.pk]), {"amount": "100", "method": "cash", "paid_on": str(timezone.localdate())})
        p = Payment.objects.filter(invoice=inv).first()
        self.assertRedirects(r, reverse("receipt", args=[p.pk]))
        self.assertEqual(inv.balance, before - 100)
        self.assertTrue(Notification.objects.filter(user=s.user, title__startswith="Payment received").exists())

    def test_invoice_status_and_bulk(self):
        s = Student.objects.get(user__username="student1")
        paid = Invoice.objects.filter(student=s, title__startswith="Tuition").first()
        self.assertEqual(paid.status, "Paid")
        self.login("admin")
        dept = Department.objects.get(code="BBA")
        data = {"department": dept.pk, "semester": "", "title": "Exam Fee", "amount": "50", "due_date": str(timezone.localdate() + timedelta(days=30))}
        self.client.post(reverse("invoice_bulk"), data)
        n = Invoice.objects.filter(title="Exam Fee").count()
        self.assertEqual(n, Student.objects.approved().filter(department=dept).count())
        self.client.post(reverse("invoice_bulk"), data)           # duplicates skipped
        self.assertEqual(Invoice.objects.filter(title="Exam Fee").count(), n)

    def test_library_issue_return_fine(self):
        self.login("admin")
        book = Book.objects.create(title="Test Book", author="A", copies=1)
        s = User.objects.get(username="student3")
        today = timezone.localdate()
        r = self.client.post(reverse("book_issue"), {"book": book.pk, "borrower": s.pk, "issued_on": str(today - timedelta(days=20)), "due_on": str(today - timedelta(days=10))})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(book.available, 0)
        again = self.client.post(reverse("book_issue"), {"book": book.pk, "borrower": s.pk, "issued_on": str(today), "due_on": str(today)})
        self.assertContains(again, "No copies")
        issue = BookIssue.objects.get(book=book)
        self.assertTrue(issue.is_overdue)
        self.assertEqual(issue.current_fine, Decimal("10.00"))
        self.client.post(reverse("book_return", args=[issue.pk]))
        issue.refresh_from_db()
        self.assertEqual((issue.returned_on, issue.fine), (today, Decimal("10.00")))
        self.assertEqual(book.available, 1)

    def test_leave_flow(self):
        self.login("student4")
        d = timezone.localdate() + timedelta(days=3)
        self.client.post(reverse("leave"), {"leave_type": "Sick", "from_date": str(d), "to_date": str(d + timedelta(days=1)), "reason": "Flu"})
        l = LeaveRequest.objects.get(reason="Flu")
        self.assertEqual(l.days, 2)
        bad = self.client.post(reverse("leave"), {"leave_type": "Sick", "from_date": str(d), "to_date": str(d - timedelta(days=1)), "reason": "Bad"})
        self.assertContains(bad, "cannot be before")
        self.login("admin")
        self.client.post(reverse("leave_manage"), {"pk": l.pk, "action": "approve", "remark": "Get well"})
        l.refresh_from_db()
        self.assertEqual((l.status, l.admin_remark), (1, "Get well"))
        self.assertTrue(Notification.objects.filter(user=l.applicant, title="Leave approved").exists())

    def test_helpdesk_flow(self):
        self.login("student5")
        self.client.post(reverse("helpdesk"), {"category": "Fees", "subject": "Invoice question", "message": "Why?"})
        t = Ticket.objects.get(subject="Invoice question")
        self.login("admin")
        self.client.post(reverse("helpdesk_manage"), {"pk": t.pk, "reply": "Because.", "resolved": "1"})
        t.refresh_from_db()
        self.assertTrue(t.resolved and t.reply == "Because.")

    def test_promote_semester(self):
        self.login("admin")
        dept = Department.objects.get(code="CSE")
        n = Student.objects.approved().filter(department=dept, semester=1).count()
        self.client.post(reverse("tools"), {"department": dept.pk, "from_semester": "1"})
        self.assertEqual(Student.objects.approved().filter(department=dept, semester=2).count(), n + 3)
        self.assertTrue(Student.objects.get(user__username="pending_student").semester == 1)   # pending untouched

    def test_crud_create_teacher_student_and_delete_protection(self):
        self.login("admin")
        dept = Department.objects.get(code="BBA")
        r = self.client.post(reverse("crud_add", args=["teacher"]), {
            "first_name": "Tina", "last_name": "Teach", "username": "tina", "email": "t@x.com", "password": "Str0ng-pass-99", "department": dept.pk,
            "designation": "Lecturer"})
        self.assertEqual(r.status_code, 302)
        t = Teacher.objects.get(user__username="tina")
        self.assertTrue(t.employee_id.startswith("T-BBA-"))
        self.assertEqual(t.user.approval_status, User.APPROVED)
        self.client.post(reverse("crud_delete", args=["department", dept.pk]))        # has courses -> protected
        self.assertTrue(Department.objects.filter(pk=dept.pk).exists())

    def test_csv_exports(self):
        self.login("admin")
        for url in (reverse("crud_list", args=["student"]), reverse("fees_manage"), reverse("reports")):
            r = self.client.get(url, {"export": "csv"})
            self.assertEqual(r["Content-Type"], "text/csv")
            self.assertGreater(len(r.content), 50)

    def test_search_filters_and_pagination(self):
        self.login("admin")
        r = self.client.get(reverse("crud_list", args=["student"]), {"department": Department.objects.get(code="EEE").pk, "semester": 1})
        self.assertContains(r, "EEE-")
        self.assertNotContains(r, "CSE-2")
        r = self.client.get(reverse("crud_list", args=["student"]), {"q": "student1"})
        self.assertContains(r, "Emma")
        r = self.client.get(reverse("crud_list", args=["student"]), {"page": 2})
        self.assertEqual(r.status_code, 200)

    def test_notifications_read_flow(self):
        self.login("student1")
        n = Notification.objects.filter(user__username="student1").first()
        self.assertFalse(n.is_read)
        r = self.client.get(reverse("notification_open", args=[n.pk]))
        self.assertEqual(r.status_code, 302)
        n.refresh_from_db()
        self.assertTrue(n.is_read)
        self.client.post(reverse("notifications_read_all"))
        self.assertEqual(Notification.objects.filter(user__username="student1", is_read=False).count(), 0)
        self.login("student2")
        self.assertEqual(self.client.get(reverse("notification_open", args=[n.pk])).status_code, 404)

    def test_profile_and_password_change(self):
        self.login("student1")
        self.client.post(reverse("profile"), {"action": "profile", "first_name": "Emmy", "last_name": "Wilson", "email": "e@x.com", "phone": "123"})
        self.assertEqual(User.objects.get(username="student1").first_name, "Emmy")
        self.client.post(reverse("profile"), {"action": "password", "old_password": "password123", "new_password1": "Br4nd-new-pass!", "new_password2": "Br4nd-new-pass!"})
        self.client.logout()
        self.assertTrue(self.client.login(username="student1", password="Br4nd-new-pass!"))

    def test_calendar_navigation(self):
        self.login("student1")
        self.assertEqual(self.client.get(reverse("calendar"), {"month": "2027-02"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("calendar"), {"month": "garbage"}).status_code, 200)
