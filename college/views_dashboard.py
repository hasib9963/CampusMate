from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.shortcuts import render
from django.utils import timezone

from .decorators import any_role
from .models import (Assignment, Attendance, AttendanceRecord, BookIssue, Course, Department, Event, Exam, Invoice,
                     LeaveRequest, Mark, Notice, Payment, SiteSettings, Student, Submission, Teacher, Ticket, TimetableSlot, User)
from .utils import attendance_stats, chart, courses_for, notices_for, transcript

TONES = {"good": "#10b981", "warn": "#f59e0b", "bad": "#ef4444"}


@any_role
def dashboard(request):
    view = {User.ADMIN: admin_dashboard, User.TEACHER: teacher_dashboard, User.STUDENT: student_dashboard}[request.user.role]
    return view(request)


def admin_dashboard(request):
    today = timezone.localdate()
    depts = Department.objects.annotate(n=Count("student", filter=Q(student__user__approval_status=User.APPROVED), distinct=True))
    start = today - timedelta(days=13)
    rows = (AttendanceRecord.objects.filter(attendance__date__gte=start).values("attendance__date")
            .annotate(total=Count("id"), present=Count("id", filter=~Q(status="A"))).order_by("attendance__date"))
    billed = Invoice.objects.aggregate(s=Sum("amount"))["s"] or 0
    collected = Payment.objects.aggregate(s=Sum("amount"))["s"] or 0
    cards = [
        ("Students", Student.objects.approved().count(), "primary", "mortarboard-fill", "crud_list", "student"),
        ("Teachers", Teacher.objects.approved().count(), "success", "person-badge-fill", "crud_list", "teacher"),
        ("Departments", Department.objects.count(), "warning", "building", "crud_list", "department"),
        ("Courses", Course.objects.count(), "info", "journal-bookmark-fill", "crud_list", "course"),
    ]
    attention = [
        ("Registrations awaiting approval", User.objects.filter(approval_status=User.PENDING, role__in=(2, 3)).count(), "hod_approvals", "person-check-fill", "danger"),
        ("Leave requests to review", LeaveRequest.objects.filter(status=0).count(), "leave_manage", "envelope-paper-fill", "warning"),
        ("Open helpdesk tickets", Ticket.objects.filter(resolved=False).count(), "helpdesk_manage", "life-preserver", "info"),
        ("Overdue library books", BookIssue.objects.filter(returned_on__isnull=True, due_on__lt=today).count(), "issued_books", "book-half", "danger"),
        ("Overdue fee invoices", sum(1 for i in Invoice.objects.filter(due_date__lt=today) if i.balance > 0), "fees_manage", "cash-coin", "warning"),
    ]
    charts = [
        chart("c1", "bar", "Students per department", [d.code for d in depts], ("Students", [d.n for d in depts])),
        chart("c2", "line", "Attendance rate — last 14 days (%)", [r["attendance__date"].strftime("%d %b") for r in rows],
              ("Attendance %", [round(100 * r["present"] / r["total"], 1) for r in rows]), decimals=0, suffix="%"),
        chart("c3", "doughnut", "Fee collection", ["Collected", "Outstanding"], ("Amount", [float(collected), float(billed - collected)]),
              colors=[TONES["good"], TONES["bad"]]),
    ]
    return render(request, "dashboard_admin.html", {
        "cards": cards, "charts": charts, "attention": [a for a in attention if a[1]],
        "notices": Notice.objects.select_related("created_by")[:5],
        "events": Event.objects.filter(Q(start_date__gte=today) | Q(end_date__gte=today))[:5],
        "collected": collected, "billed": billed})


def teacher_dashboard(request):
    t = request.user.teacher
    today = timezone.localdate()
    now = timezone.now()
    courses = list(Course.objects.filter(teacher=t))
    slots = (TimetableSlot.objects.filter(course__teacher=t, weekday=today.weekday()).select_related("course", "room")
             .order_by("start_time"))
    taken = set(Attendance.objects.filter(course__in=courses, date=today).values_list("course_id", flat=True))
    today_classes = [{"slot": s, "taken": s.course_id in taken} for s in slots]
    pending_attendance = [c for c in {s.course for s in slots} if c.pk not in taken]
    n_students = Student.objects.approved().filter(
        Q(*[Q(department=c.department, semester=c.semester) for c in courses], _connector=Q.OR)).count() if courses else 0
    att = []
    for c in courses:
        agg = AttendanceRecord.objects.filter(attendance__course=c).aggregate(total=Count("id"), present=Count("id", filter=~Q(status="A")))
        att.append(round(100 * agg["present"] / agg["total"], 1) if agg["total"] else 0)
    avg = {r["exam__course"]: r for r in Mark.objects.filter(exam__course__in=courses).values("exam__course")
           .annotate(got=Sum("marks"), mx=Sum("exam__max_marks"))}
    marks_pct = [round(100 * avg[c.pk]["got"] / avg[c.pk]["mx"], 1) if c.pk in avg and avg[c.pk]["mx"] else 0 for c in courses]
    cards = [
        ("My courses", len(courses), "primary", "journal-bookmark-fill", "my_courses", None),
        ("My students", n_students, "success", "people-fill", "my_courses", None),
        ("To grade", Submission.objects.filter(assignment__course__in=courses, marks__isnull=True).count(), "warning", "pencil-square", "assignments", None),
        ("Classes today", len(today_classes), "info", "calendar-event-fill", "timetable", None),
    ]
    charts = [
        chart("c1", "bar", "Average attendance per course (%)", [c.code for c in courses], ("Attendance %", att), suffix="%",
              colors=[TONES["good"] if v >= 75 else TONES["warn"] if v >= 65 else TONES["bad"] for v in att]),
        chart("c2", "bar", "Average marks per course (%)", [c.code for c in courses], ("Marks %", marks_pct), suffix="%"),
    ]
    return render(request, "dashboard_teacher.html", {
        "cards": cards, "charts": charts, "today_classes": today_classes, "pending_attendance": pending_attendance,
        "exams": Exam.objects.filter(course__in=courses, date__gte=today).select_related("course")[:5],
        "to_grade": Assignment.objects.filter(course__in=courses).annotate(
            n=Count("submissions", filter=Q(submissions__marks__isnull=True))).filter(n__gt=0).select_related("course")[:5],
        "notices": notices_for(request.user)[:4], "now": now})


def student_dashboard(request):
    s = request.user.student
    today = timezone.localdate()
    threshold = SiteSettings.get().attendance_threshold
    courses = list(courses_for(request.user))
    att_rows = [{"course": c, **attendance_stats(s, c)} for c in courses]
    overall = attendance_stats(s)
    low = [r for r in att_rows if r["percent"] is not None and r["percent"] < threshold]
    results, cgpa = transcript(s)
    invoices = list(s.invoices.all())
    balance = sum(i.balance for i in invoices)
    slots = (TimetableSlot.objects.filter(course__in=courses, weekday=today.weekday()).select_related("course", "room", "course__teacher__user")
             .order_by("start_time"))
    cards = [
        ("Attendance", f"{overall['percent']:g}%" if overall["percent"] is not None else "—", "success" if not low else "danger", "pie-chart-fill", "my_attendance", None),
        ("CGPA", f"{cgpa:.2f}" if cgpa is not None else "—", "primary", "award-fill", "my_results", None),
        ("Fee balance", f"{SiteSettings.get().currency}{balance:,.0f}", "warning" if balance > 0 else "success", "cash-coin", "my_fees", None),
        ("Classes today", slots.count(), "info", "calendar-event-fill", "timetable", None),
    ]
    charts = [
        chart("c1", "bar", "Attendance by course (%)", [r["course"].code for r in att_rows],
              ("Attendance %", [r["percent"] or 0 for r in att_rows]), suffix="%",
              colors=[TONES["good"] if (r["percent"] or 100) >= threshold else TONES["bad"] for r in att_rows]),
        chart("c2", "bar", "Results by course (%)", [r["course"].code for r in results], ("Marks %", [r["percent"] for r in results]), suffix="%"),
    ]
    return render(request, "dashboard_student.html", {
        "cards": cards, "charts": charts, "today_classes": slots, "att_rows": att_rows, "low": low, "threshold": threshold,
        "assignments": Assignment.objects.filter(course__in=courses, due_at__gte=timezone.now()).exclude(submissions__student=s).select_related("course").order_by("due_at")[:5],
        "exams": Exam.objects.filter(course__in=courses, date__gte=today).select_related("course").order_by("date")[:5],
        "borrowed": BookIssue.objects.filter(borrower=request.user, returned_on__isnull=True).select_related("book"),
        "notices": notices_for(request.user)[:4], "balance": balance})
