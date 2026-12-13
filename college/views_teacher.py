"""Course hub shared by admin / teacher / student, plus the teacher's academic tools."""
from datetime import timedelta

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import any_role, role_required, student_only
from .forms import AssignmentForm, ExamForm, MaterialForm
from .models import (Assignment, Attendance, AttendanceRecord, Course, Exam, Mark, Material, Notice, SiteSettings, Student,
                     Submission, TimetableSlot, User)
from .utils import attendance_stats, courses_for, course_result, notify

manager = role_required(User.ADMIN, User.TEACHER)


def _managed_course(request, pk):
    """Course the current user may manage (admin: any; teacher: their own)."""
    c = get_object_or_404(Course.objects.select_related("department", "teacher__user"), pk=pk)
    u = request.user
    if u.is_admin or (u.is_teacher and c.teacher_id == u.teacher.pk):
        return c
    raise Http404


def _course_tab(course, tab):
    return f"{reverse('course_detail', args=[course.pk])}?tab={tab}"


# ------------------------------------------------------------------ course hub
@any_role
def course_detail(request, pk):
    u = request.user
    course = get_object_or_404(Course.objects.select_related("department", "teacher__user"), pk=pk)
    is_manager = u.is_admin or (u.is_teacher and course.teacher_id == u.teacher.pk)
    if not is_manager and not (u.is_student and courses_for(u).filter(pk=pk).exists()):
        raise Http404
    threshold = SiteSettings.get().attendance_threshold
    ctx = {"course": course, "is_manager": is_manager, "tab": request.GET.get("tab", "overview"), "threshold": threshold,
           "slots": course.slots.select_related("room"), "materials": course.materials.all(),
           "notices": Notice.objects.filter(course=course)[:5]}
    now = timezone.now()
    if is_manager:
        roster = []
        for s in course.students():
            agg = Mark.objects.filter(student=s, exam__course=course).aggregate(got=Sum("marks"), mx=Sum("exam__max_marks"))
            roster.append({"student": s, "att": attendance_stats(s, course),
                           "marks": round(100 * agg["got"] / agg["mx"], 1) if agg["mx"] else None})
        ctx["roster"] = roster
        ctx["sessions"] = (Attendance.objects.filter(course=course).annotate(
            present=Count("records", filter=~Q(records__status="A")), total=Count("records"))[:12])
        ctx["exams"] = course.exams.annotate(n_marks=Count("marks"))
        ctx["assignments"] = course.assignments.annotate(total=Count("submissions"),
                                                         ungraded=Count("submissions", filter=Q(submissions__marks__isnull=True)))
    else:
        s = u.student
        ctx["my_att"] = attendance_stats(s, course)
        ctx["recent_att"] = AttendanceRecord.objects.filter(student=s, attendance__course=course).select_related("attendance").order_by("-attendance__date")[:10]
        ctx["result"] = course_result(s, course)
        ctx["exams"] = course.exams.all()
        subs = {x.assignment_id: x for x in Submission.objects.filter(student=s, assignment__course=course)}
        rows = []
        for a in course.assignments.all():
            sub = subs.get(a.pk)
            status = ("Graded" if sub.marks is not None else ("Late submission" if sub.is_late else "Submitted")) if sub else ("Missing" if a.due_at < now else "Due")
            rows.append({"a": a, "sub": sub, "status": status})
        ctx["assignment_rows"] = rows
    return render(request, "course_detail.html", ctx)


# ------------------------------------------------------------------ attendance
@manager
def attendance_take(request, course_id):
    course = _managed_course(request, course_id)
    today = timezone.localdate()
    try:
        day = timezone.datetime.strptime(request.GET.get("date") or request.POST.get("date") or str(today), "%Y-%m-%d").date()
    except ValueError:
        day = today
    students = list(course.students())
    existing = {r.student_id: r.status for r in AttendanceRecord.objects.filter(attendance__course=course, attendance__date=day)}
    if request.method == "POST":
        if day > today:
            messages.error(request, "You cannot take attendance for a future date.")
            return redirect(request.get_full_path())
        att, _ = Attendance.objects.get_or_create(course=course, date=day, defaults={"taken_by": request.user})
        threshold = SiteSettings.get().attendance_threshold
        warned = []
        for s in students:
            status = request.POST.get(f"status_{s.pk}", "P")
            if status not in ("P", "A", "L"):
                status = "P"
            AttendanceRecord.objects.update_or_create(attendance=att, student=s, defaults={"status": status})
            if status == "A" and existing.get(s.pk) != "A":
                pct = attendance_stats(s, course)["percent"]
                if pct is not None and pct < threshold:
                    warned.append(s.user)
                    notify([s.user], f"Low attendance in {course.code}", f"Your attendance is {pct:g}% (minimum {threshold}%).", reverse("my_attendance"))
        messages.success(request, f"Attendance saved for {day:%d %b %Y}." + (f" {len(warned)} student(s) below {threshold}% were warned." if warned else ""))
        return redirect(f"{reverse('attendance_take', args=[course.pk])}?date={day}")
    rows = [(s, existing.get(s.pk, "P")) for s in students]
    recent = Attendance.objects.filter(course=course).values_list("date", flat=True)[:8]
    return render(request, "attendance_take.html", {"course": course, "rows": rows, "day": day, "recent": recent,
                                                    "saved": bool(existing), "today": today})


# ------------------------------------------------------------------ exams & marks
def _form_page(request, form, title, back, subtitle=""):
    return render(request, "form.html", {"title": title, "form": form, "back_url": back, "subtitle": subtitle})


@manager
def exam_add(request, course_id):
    course = _managed_course(request, course_id)
    form = ExamForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        e = form.save(commit=False)
        e.course = course
        e.save()
        notify([s.user for s in course.students()], f"Exam scheduled: {e.course.code} {e.title}",
               f"{e.date:%A, %d %b} · {e.max_marks:g} marks", reverse("calendar"))
        messages.success(request, "Exam scheduled; students were notified.")
        return redirect(_course_tab(course, "exams"))
    return _form_page(request, form, f"Schedule exam · {course.code}", _course_tab(course, "exams"))


@manager
def exam_edit(request, pk):
    exam = get_object_or_404(Exam, pk=pk)
    course = _managed_course(request, exam.course_id)
    form = ExamForm(request.POST or None, instance=exam)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Exam updated.")
        return redirect(_course_tab(course, "exams"))
    return _form_page(request, form, f"Edit exam · {course.code}", _course_tab(course, "exams"))


@manager
@require_POST
def exam_delete(request, pk):
    exam = get_object_or_404(Exam, pk=pk)
    course = _managed_course(request, exam.course_id)
    exam.delete()
    messages.success(request, "Exam deleted.")
    return redirect(_course_tab(course, "exams"))


@manager
def exam_marks(request, pk):
    exam = get_object_or_404(Exam.objects.select_related("course"), pk=pk)
    course = _managed_course(request, exam.course_id)
    students = list(course.students())
    existing = {m.student_id: m.marks for m in exam.marks.all()}
    errors = {}
    if request.method == "POST":
        parsed = {}
        for s in students:
            raw = request.POST.get(f"marks_{s.pk}", "").strip()
            if raw == "":
                continue
            try:
                val = float(raw)
                if not 0 <= val <= exam.max_marks:
                    raise ValueError
                parsed[s.pk] = val
            except ValueError:
                errors[s.pk] = f"Enter a number between 0 and {exam.max_marks:g}"
        if not errors:
            for sid, val in parsed.items():
                Mark.objects.update_or_create(exam=exam, student_id=sid, defaults={"marks": val})
            if request.POST.get("publish") == "1" and not exam.results_published:
                exam.results_published = True
                exam.save(update_fields=["results_published"])
                notify([s.user for s in students if s.pk in parsed or s.pk in existing], f"Results published: {exam.course.code} {exam.title}",
                       "Open your results to see your marks and grade.", reverse("my_results"))
                messages.success(request, "Marks saved and results published to students.")
            else:
                messages.success(request, "Marks saved.")
            return redirect(_course_tab(course, "exams"))
        messages.error(request, "Please fix the highlighted marks.")
        existing = {**existing, **{s.pk: request.POST.get(f"marks_{s.pk}", "") for s in students if s.pk in errors}}
    rows = [{"student": s, "value": existing.get(s.pk, ""), "error": errors.get(s.pk)} for s in students]
    return render(request, "exam_marks.html", {"exam": exam, "course": course, "rows": rows})


@manager
@require_POST
def exam_publish(request, pk):
    exam = get_object_or_404(Exam, pk=pk)
    course = _managed_course(request, exam.course_id)
    exam.results_published = not exam.results_published
    exam.save(update_fields=["results_published"])
    if exam.results_published:
        notify([m.student.user for m in exam.marks.select_related("student__user")], f"Results published: {course.code} {exam.title}",
               "Open your results to see your marks and grade.", reverse("my_results"))
    messages.success(request, "Results published." if exam.results_published else "Results hidden from students.")
    return redirect(_course_tab(course, "exams"))


# ------------------------------------------------------------------ assignments
@manager
def assignment_add(request, course_id):
    course = _managed_course(request, course_id)
    form = AssignmentForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.course, a.created_by = course, request.user
        a.save()
        notify([s.user for s in course.students()], f"New assignment: {course.code} {a.title}",
               f"Due {timezone.localtime(a.due_at):%d %b %Y, %H:%M}", reverse("assignment_detail", args=[a.pk]))
        messages.success(request, "Assignment created; students were notified.")
        return redirect(_course_tab(course, "assignments"))
    return _form_page(request, form, f"New assignment · {course.code}", _course_tab(course, "assignments"))


@manager
def assignment_edit(request, pk):
    a = get_object_or_404(Assignment, pk=pk)
    course = _managed_course(request, a.course_id)
    form = AssignmentForm(request.POST or None, request.FILES or None, instance=a)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Assignment updated.")
        return redirect("assignment_detail", pk=a.pk)
    return _form_page(request, form, f"Edit assignment · {course.code}", reverse("assignment_detail", args=[a.pk]))


@manager
@require_POST
def assignment_delete(request, pk):
    a = get_object_or_404(Assignment, pk=pk)
    course = _managed_course(request, a.course_id)
    a.delete()
    messages.success(request, "Assignment deleted.")
    return redirect(_course_tab(course, "assignments"))


@any_role
def assignment_detail(request, pk):
    u = request.user
    a = get_object_or_404(Assignment.objects.select_related("course__department", "course__teacher__user"), pk=pk)
    course = a.course
    now = timezone.now()
    if u.is_student:
        if not courses_for(u).filter(pk=course.pk).exists():
            raise Http404
        s = u.student
        sub = Submission.objects.filter(assignment=a, student=s).first()
        if request.method == "POST":
            if sub and sub.marks is not None:
                messages.error(request, "This submission has already been graded and can no longer be changed.")
                return redirect("assignment_detail", pk=a.pk)
            text, f = request.POST.get("text", "").strip(), request.FILES.get("file")
            if not text and not f:
                messages.error(request, "Attach a file or write an answer before submitting.")
                return redirect("assignment_detail", pk=a.pk)
            sub = sub or Submission(assignment=a, student=s)
            sub.text, sub.submitted_at = text, now
            if f:
                sub.file = f
            sub.save()
            if course.teacher_id:
                notify([course.teacher.user], f"Submission: {s.user.display_name}", f"{course.code} · {a.title}", reverse("assignment_detail", args=[a.pk]))
            messages.success(request, "Submitted!" + (" (marked late)" if sub.is_late else ""))
            return redirect("assignment_detail", pk=a.pk)
        return render(request, "assignment_detail.html", {"a": a, "course": course, "sub": sub, "now": now, "is_manager": False})
    if not (u.is_admin or course.teacher_id == u.teacher.pk):
        raise Http404
    students = list(course.students())
    subs = {x.student_id: x for x in a.submissions.select_related("student__user")}
    if request.method == "POST":
        changed = 0
        for s in students:
            sub = subs.get(s.pk)
            raw = request.POST.get(f"marks_{s.pk}", "").strip()
            if not sub or raw == "":
                continue
            try:
                val = float(raw)
            except ValueError:
                continue
            if not 0 <= val <= a.max_marks:
                messages.error(request, f"Marks for {s} must be between 0 and {a.max_marks:g}.")
                continue
            fb = request.POST.get(f"feedback_{s.pk}", "").strip()
            if sub.marks != val or sub.feedback != fb:
                sub.marks, sub.feedback, sub.graded_at = val, fb, now
                sub.save()
                notify([s.user], f"Graded: {course.code} {a.title}", f"You scored {val:g}/{a.max_marks:g}", reverse("assignment_detail", args=[a.pk]))
                changed += 1
        if changed:
            messages.success(request, f"{changed} grade(s) saved and students notified.")
        return redirect("assignment_detail", pk=a.pk)
    rows = [{"student": s, "sub": subs.get(s.pk)} for s in students]
    return render(request, "assignment_detail.html", {"a": a, "course": course, "rows": rows, "now": now, "is_manager": True,
                                                      "n_sub": len(subs), "n_students": len(students)})


# ------------------------------------------------------------------ materials
@manager
def material_add(request, course_id):
    course = _managed_course(request, course_id)
    form = MaterialForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        m = form.save(commit=False)
        m.course, m.uploaded_by = course, request.user
        m.save()
        notify([s.user for s in course.students()], f"New material: {course.code}", m.title, _course_tab(course, "materials"))
        messages.success(request, "Material shared with the class.")
        return redirect(_course_tab(course, "materials"))
    return _form_page(request, form, f"Share material · {course.code}", _course_tab(course, "materials"),
                      "Upload a file or paste a link (or both).")


@manager
@require_POST
def material_delete(request, pk):
    m = get_object_or_404(Material, pk=pk)
    course = _managed_course(request, m.course_id)
    m.delete()
    messages.success(request, "Material removed.")
    return redirect(_course_tab(course, "materials"))
