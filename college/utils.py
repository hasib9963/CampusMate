"""Business logic shared by views: grades, attendance, notifications, notice targeting, CSV."""
import csv
from decimal import Decimal

from django.db.models import Q
from django.http import HttpResponse

from .models import (AttendanceRecord, Course, Mark, Notice, Notification, Student, Teacher, User)

# Standard 4.0 grading scale: (minimum percent, letter, grade points)
GRADE_SCALE = [(90, "A", 4.0), (85, "A-", 3.7), (80, "B+", 3.3), (75, "B", 3.0), (70, "B-", 2.7),
               (65, "C+", 2.3), (60, "C", 2.0), (50, "D", 1.0), (0, "F", 0.0)]


def grade_for(percent):
    for minimum, letter, points in GRADE_SCALE:
        if percent >= minimum:
            return letter, points
    return "F", 0.0


def attendance_stats(student, course=None):
    qs = AttendanceRecord.objects.filter(student=student)
    if course is not None:
        qs = qs.filter(attendance__course=course)
    total = qs.count()
    attended = qs.exclude(status=AttendanceRecord.ABSENT).count()
    return {"total": total, "attended": attended, "percent": round(100 * attended / total, 1) if total else None}


def course_result(student, course, published_only=True):
    marks = Mark.objects.filter(student=student, exam__course=course).select_related("exam")
    if published_only:
        marks = marks.filter(exam__results_published=True)
    marks = list(marks)
    if not marks:
        return None
    got = sum(m.marks for m in marks)
    maximum = sum(m.exam.max_marks for m in marks)
    percent = round(100 * got / maximum, 1) if maximum else 0
    letter, points = grade_for(percent)
    return {"course": course, "obtained": got, "maximum": maximum, "percent": percent, "grade": letter,
            "points": points, "credits": course.credits, "marks": marks}


def transcript(student, published_only=True):
    """All course results for a student plus credit-weighted CGPA."""
    qs = Mark.objects.filter(student=student)
    if published_only:
        qs = qs.filter(exam__results_published=True)
    course_ids = qs.values_list("exam__course", flat=True).distinct()
    rows = []
    for course in Course.objects.filter(pk__in=list(course_ids)).order_by("semester", "code"):
        r = course_result(student, course, published_only)
        if r:
            rows.append(r)
    credits = sum(r["credits"] for r in rows)
    cgpa = round(sum(r["points"] * r["credits"] for r in rows) / credits, 2) if credits else None
    return rows, cgpa


def notify(users, title, message="", link=""):
    unique = {u.pk: u for u in users}.values()
    Notification.objects.bulk_create([Notification(user=u, title=title, message=message[:300], link=link) for u in unique])


def notices_for(user):
    qs = Notice.objects.select_related("created_by", "department", "course")
    if user.role == User.ADMIN:
        return qs
    if user.role == User.TEACHER:
        t = user.teacher
        return qs.filter(Q(created_by=user) | (Q(audience__in=[Notice.ALL, Notice.TEACHERS]) & Q(course__isnull=True)
                                              & (Q(department__isnull=True) | Q(department=t.department))))
    s = user.student
    return (qs.filter(audience__in=[Notice.ALL, Notice.STUDENTS])
            .filter(Q(department__isnull=True) | Q(department=s.department))
            .filter(Q(course__isnull=True) | Q(course__department=s.department, course__semester=s.semester)))


def notice_recipients(n):
    if n.course_id:
        return [s.user for s in n.course.students()]
    out = []
    for model, aud in ((Teacher, Notice.TEACHERS), (Student, Notice.STUDENTS)):
        if n.audience in (Notice.ALL, aud):
            qs = model.objects.approved().select_related("user")
            if n.department_id:
                qs = qs.filter(department=n.department)
            out += [p.user for p in qs]
    return [u for u in out if u.pk != n.created_by_id]


def courses_for(user):
    """Courses a user works with: all (admin), taught (teacher) or enrolled (student)."""
    if user.role == User.ADMIN:
        return Course.objects.all()
    if user.role == User.TEACHER:
        return Course.objects.filter(teacher=user.teacher)
    s = user.student
    return Course.objects.filter(department=s.department, semester=s.semester)


def csv_response(filename, headers, rows):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    w = csv.writer(resp)
    w.writerow(headers)
    for r in rows:
        w.writerow(["" if c is None else str(c) for c in r])
    return resp


def money(value, symbol="$"):
    return f"{symbol}{Decimal(value):,.2f}"


def chart(cid, ctype, title, labels, *datasets, decimals=0, colors=None, suffix=""):
    """Chart.js spec rendered by dashboard templates. datasets = (label, data) tuples."""
    return {"id": cid, "type": ctype, "title": title, "labels": list(labels), "decimals": decimals, "colors": colors,
            "suffix": suffix, "datasets": [{"label": l, "data": list(d)} for l, d in datasets]}
