from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .decorators import any_role, student_only
from .models import AttendanceRecord, BookIssue, Course, Payment, SiteSettings, Student, User
from .utils import attendance_stats, courses_for, transcript


@student_only
def my_attendance(request):
    s = request.user.student
    threshold = SiteSettings.get().attendance_threshold
    rows = []
    for c in courses_for(request.user).select_related("teacher__user"):
        st = attendance_stats(s, c)
        absent = AttendanceRecord.objects.filter(student=s, attendance__course=c, status="A").count()
        # classes you can still miss while staying at/above the threshold
        can_miss = None
        if st["total"]:
            can_miss = max(int(st["attended"] * 100 / threshold - st["total"]), 0)
        rows.append({"course": c, **st, "absent": absent, "can_miss": can_miss})
    recent = (AttendanceRecord.objects.filter(student=s).select_related("attendance__course").order_by("-attendance__date")[:15])
    low = sum(1 for r in rows if r["percent"] is not None and r["percent"] < threshold)
    return render(request, "my_attendance.html", {"low_count": low, "rows": rows, "recent": recent, "threshold": threshold, "overall": attendance_stats(s)})


@student_only
def my_results(request):
    results, cgpa = transcript(request.user.student)
    return render(request, "my_results.html", {"results": results, "cgpa": cgpa, "student": request.user.student,
                                               "credits": sum(r["credits"] for r in results)})


@student_only
def my_fees(request):
    s = request.user.student
    invoices = list(s.invoices.prefetch_related("payments"))
    return render(request, "my_fees.html", {
        "invoices": invoices, "billed": sum(i.amount for i in invoices), "paid": sum(i.paid for i in invoices),
        "balance": sum(i.balance for i in invoices), "payments": Payment.objects.filter(invoice__student=s).select_related("invoice")})


def _can_view_student(user, student):
    if user.is_admin or (user.is_student and user.student.pk == student.pk):
        return True
    return user.is_teacher and (Course.objects.filter(teacher=user.teacher, department=student.department).exists()
                                or user.teacher.department_id == student.department_id)


@any_role
def report_card(request, student_id):
    student = get_object_or_404(Student.objects.select_related("user", "department", "academic_year"), pk=student_id)
    if not _can_view_student(request.user, student):
        raise Http404
    results, cgpa = transcript(student)
    return render(request, "report_card.html", {"student": student, "results": results, "cgpa": cgpa,
                                                "credits": sum(r["credits"] for r in results), "att": attendance_stats(student)})


@any_role
def student_detail(request, pk):
    student = get_object_or_404(Student.objects.select_related("user", "department", "academic_year"), pk=pk)
    if not _can_view_student(request.user, student) or request.user.is_student:
        raise Http404
    threshold = SiteSettings.get().attendance_threshold
    courses = Course.objects.filter(department=student.department, semester=student.semester)
    att = [{"course": c, **attendance_stats(student, c)} for c in courses]
    results, cgpa = transcript(student)
    invoices = list(student.invoices.all())
    return render(request, "student_detail.html", {
        "s": student, "att": att, "overall": attendance_stats(student), "results": results, "cgpa": cgpa, "threshold": threshold,
        "invoices": invoices, "balance": sum(i.balance for i in invoices),
        "books": BookIssue.objects.filter(borrower=student.user, returned_on__isnull=True).select_related("book")})


@any_role
def receipt(request, pk):
    p = get_object_or_404(Payment.objects.select_related("invoice__student__user", "invoice__student__department", "received_by"), pk=pk)
    u = request.user
    if not (u.is_admin or (u.is_student and p.invoice.student_id == u.student.pk)):
        raise Http404
    return render(request, "receipt.html", {"p": p})
