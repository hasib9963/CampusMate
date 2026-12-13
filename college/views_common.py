import calendar as pycal
from collections import defaultdict
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import admin_only, any_role, role_required
from .forms import (LeaveForm, NoticeAdminForm, NoticeTeacherForm, ProfileForm, TicketForm, style)
from .models import (Assignment, Book, BookIssue, Course, Department, Event, Exam, LeaveRequest, Notice, Notification, SiteSettings,
                     Student, Submission, Teacher, Ticket, TimetableSlot, User)
from .utils import courses_for, notice_recipients, notices_for, notify, attendance_stats

teacher_or_student = role_required(User.TEACHER, User.STUDENT)


# ---------------------------------------------------------------- account
@any_role
def profile(request):
    user = request.user
    pform = ProfileForm(instance=user)
    wform = PasswordChangeForm(user)
    style(wform)
    if request.method == "POST":
        if request.POST.get("action") == "password":
            wform = PasswordChangeForm(user, request.POST)
            style(wform)
            if wform.is_valid():
                wform.save()
                update_session_auth_hash(request, wform.user)
                messages.success(request, "Password changed.")
                return redirect("profile")
        else:
            pform = ProfileForm(request.POST, request.FILES, instance=user)
            if pform.is_valid():
                pform.save()
                messages.success(request, "Profile updated.")
                return redirect("profile")
    extra = None
    if user.is_student:
        extra = user.student
    elif user.is_teacher:
        extra = user.teacher
    return render(request, "profile.html", {"pform": pform, "wform": wform, "extra": extra})


# ---------------------------------------------------------------- notifications
@any_role
def notifications(request):
    page = Paginator(request.user.notifications.all(), 25).get_page(request.GET.get("page"))
    return render(request, "notifications.html", {"page": page})


@any_role
def notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    n.is_read = True
    n.save(update_fields=["is_read"])
    return redirect(n.link or "notifications")


@any_role
@require_POST
def notifications_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect(request.POST.get("next") or "notifications")


# ---------------------------------------------------------------- notices
@any_role
def notices(request):
    qs = notices_for(request.user)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(body__icontains=q))
    page = Paginator(qs, 10).get_page(request.GET.get("page"))
    can_post = request.user.role in (User.ADMIN, User.TEACHER)
    return render(request, "notices.html", {"page": page, "can_post": can_post, "q": q})


@role_required(User.ADMIN, User.TEACHER)
def notice_add(request):
    u = request.user
    form = (NoticeAdminForm(request.POST or None) if u.is_admin
            else NoticeTeacherForm(request.POST or None, teacher=u.teacher))
    if request.method == "POST" and form.is_valid():
        n = form.save(commit=False)
        n.created_by = u
        if u.is_teacher:
            n.audience, n.department = Notice.STUDENTS, n.course.department
        n.save()
        notify(notice_recipients(n), f"{'📌 ' if n.pinned else ''}{n.title}", n.body[:140], reverse("notices"))
        messages.success(request, "Notice published and recipients notified.")
        return redirect("notices")
    return render(request, "form.html", {"title": "Post a notice", "form": form, "back_url": reverse("notices"),
                                         "subtitle": "Recipients get an in-app notification immediately."})


@role_required(User.ADMIN, User.TEACHER)
@require_POST
def notice_delete(request, pk):
    n = get_object_or_404(Notice, pk=pk)
    if not (request.user.is_admin or n.created_by_id == request.user.pk):
        raise Http404
    n.delete()
    messages.success(request, "Notice deleted.")
    return redirect("notices")


# ---------------------------------------------------------------- calendar
EVENT_TONES = {"holiday": "success", "exam": "danger", "event": "primary", "deadline": "warning", "meeting": "info"}


@any_role
def calendar_view(request):
    today = timezone.localdate()
    try:
        y, m = (int(x) for x in request.GET.get("month", "").split("-"))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        first = today.replace(day=1)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    items = defaultdict(list)
    events = Event.objects.filter(start_date__lte=last).filter(
        Q(end_date__gte=first) | Q(end_date__isnull=True, start_date__gte=first))
    for e in events:
        d, end = max(e.start_date, first), min(e.end_date or e.start_date, last)
        while d <= end:
            items[d].append({"title": e.title, "tone": EVENT_TONES[e.kind], "icon": "calendar-event"})
            d += timedelta(days=1)
    courses = courses_for(request.user)
    exams = Exam.objects.filter(course__in=courses, date__range=(first, last)).select_related("course")
    if request.user.is_admin:   # one chip per day for admins, instead of every course's exam
        per_day = defaultdict(int)
        for ex in exams:
            per_day[ex.date] += 1
        for d, n in per_day.items():
            items[d].append({"title": f"{n} exam{'s' if n != 1 else ''} scheduled", "tone": "danger", "icon": "pencil-square"})
    else:
        for ex in exams:
            items[ex.date].append({"title": f"{ex.course.code} {ex.title}", "tone": "danger", "icon": "pencil-square"})
    if not request.user.is_admin:
        for a in Assignment.objects.filter(course__in=courses, due_at__date__range=(first, last)).select_related("course"):
            items[a.due_at.date()].append({"title": f"Due: {a.course.code} {a.title}", "tone": "warning", "icon": "journal-check"})
    weeks = [[{"date": d, "in_month": d.month == first.month, "today": d == today, "items": items.get(d, [])} for d in week]
             for week in pycal.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)]
    prev_m, next_m = (first - timedelta(days=1)).replace(day=1), last + timedelta(days=1)
    return render(request, "calendar.html", {
        "weeks": weeks, "month": first, "prev": prev_m.strftime("%Y-%m"), "next": next_m.strftime("%Y-%m"),
        "upcoming": Event.objects.filter(Q(start_date__gte=today) | Q(end_date__gte=today))[:8],
        "can_edit": request.user.is_admin, "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]})


# ---------------------------------------------------------------- timetable
@any_role
def timetable(request):
    u = request.user
    slots = TimetableSlot.objects.select_related("course", "course__teacher__user", "room")
    filters = None
    if u.is_student:
        s = u.student
        slots = slots.filter(course__department=s.department, course__semester=s.semester)
        subtitle = f"{s.department.name} · Semester {s.semester}"
    elif u.is_teacher:
        slots = slots.filter(course__teacher=u.teacher)
        subtitle = "Your weekly teaching schedule"
    else:
        dept = request.GET.get("department") or (Department.objects.first().pk if Department.objects.exists() else None)
        sem = request.GET.get("semester") or ""
        tch = request.GET.get("teacher") or ""
        slots = slots.filter(course__department_id=dept) if dept else slots.none()
        if sem:
            slots = slots.filter(course__semester=sem)
        if tch:
            slots = slots.filter(course__teacher_id=tch)
        filters = {"departments": Department.objects.all(), "dept": str(dept or ""), "sem": sem, "tch": tch,
                   "teachers": Teacher.objects.approved().select_related("user"), "semesters": range(1, 9)}
        subtitle = "Filter by department, semester or teacher"
    today = timezone.localdate().weekday()
    by_day = defaultdict(list)
    for s_ in slots:
        by_day[s_.weekday].append(s_)
    days = [{"index": i, "name": n, "today": i == today, "slots": by_day.get(i, [])}
            for i, n in TimetableSlot.DAYS if i < 6 or by_day.get(i)]
    return render(request, "timetable.html", {"days": days, "filters": filters, "subtitle": subtitle})


# ---------------------------------------------------------------- courses & assignments overview
@any_role
def my_courses(request):
    u = request.user
    rows = []
    for c in courses_for(u).select_related("department", "teacher__user"):
        row = {"course": c, "n_students": c.students().count(), "slots": list(c.slots.select_related("room")[:3])}
        if u.is_student:
            row["att"] = attendance_stats(u.student, c)
        rows.append(row)
    return render(request, "my_courses.html", {"rows": rows, "threshold": SiteSettings.get().attendance_threshold})


@teacher_or_student
def assignments(request):
    u = request.user
    now = timezone.now()
    courses = courses_for(u)
    rows = []
    if u.is_student:
        subs = {s.assignment_id: s for s in Submission.objects.filter(student=u.student)}
        for a in Assignment.objects.filter(course__in=courses).select_related("course").order_by("-due_at"):
            s = subs.get(a.pk)
            status = ("Graded" if s and s.marks is not None else ("Late submission" if s and s.is_late else "Submitted")) if s else ("Missing" if a.due_at < now else "Due")
            rows.append({"a": a, "sub": s, "status": status})
    else:
        for a in Assignment.objects.filter(course__in=courses).select_related("course").annotate(
                total=Count("submissions"), ungraded=Count("submissions", filter=Q(submissions__marks__isnull=True))).order_by("-due_at"):
            rows.append({"a": a, "total": a.total, "ungraded": a.ungraded, "status": "Open" if a.due_at >= now else "Closed"})
    return render(request, "assignments.html", {"rows": rows, "now": now})


# ---------------------------------------------------------------- leave
@teacher_or_student
def leave(request):
    form = LeaveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.applicant = request.user
        obj.save()
        notify(User.objects.filter(role=User.ADMIN), f"Leave request from {request.user.display_name}",
               f"{obj.leave_type} · {obj.from_date:%d %b} – {obj.to_date:%d %b}", reverse("leave_manage"))
        messages.success(request, "Leave request submitted.")
        return redirect("leave")
    return render(request, "leave.html", {"form": form, "leaves": request.user.leaves.all()})


# ---------------------------------------------------------------- helpdesk
@teacher_or_student
def helpdesk(request):
    form = TicketForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        t = form.save(commit=False)
        t.user = request.user
        t.save()
        notify(User.objects.filter(role=User.ADMIN), f"New ticket: {t.subject}", f"From {request.user.display_name}", reverse("helpdesk_manage"))
        messages.success(request, "Your request was sent to the administration.")
        return redirect("helpdesk")
    return render(request, "helpdesk.html", {"form": form, "tickets": request.user.tickets.all()})


# ---------------------------------------------------------------- library
@any_role
def library(request):
    q = request.GET.get("q", "").strip()
    cat = request.GET.get("category", "")
    books = Book.objects.all()
    if q:
        books = books.filter(Q(title__icontains=q) | Q(author__icontains=q) | Q(isbn__icontains=q))
    if cat:
        books = books.filter(category=cat)
    page = Paginator(books, 12).get_page(request.GET.get("page"))
    mine = None if request.user.is_admin else BookIssue.objects.filter(borrower=request.user).select_related("book")[:8]
    return render(request, "library.html", {
        "page": page, "q": q, "cat": cat, "mine": mine,
        "categories": Book.objects.exclude(category="").values_list("category", flat=True).distinct().order_by("category")})


# ---------------------------------------------------------------- search
@any_role
def search(request):
    u = request.user
    q = request.GET.get("q", "").strip()
    res = {}
    if len(q) >= 2:
        accessible = set(courses_for(u).values_list("pk", flat=True))
        res["courses"] = [{"c": c, "link": c.pk in accessible} for c in Course.objects.filter(Q(name__icontains=q) | Q(code__icontains=q)).select_related("department")[:8]]
        name_q = lambda p: Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q) | Q(user__username__icontains=q)
        if u.is_admin:
            res["students"] = Student.objects.approved().filter(name_q("") | Q(roll_no__icontains=q)).select_related("user", "department")[:8]
            res["teachers"] = Teacher.objects.approved().filter(name_q("") | Q(employee_id__icontains=q)).select_related("user", "department")[:8]
        elif u.is_teacher:
            res["students"] = Student.objects.approved().filter(name_q("") | Q(roll_no__icontains=q),
                department__in=Course.objects.filter(teacher=u.teacher).values("department")).select_related("user", "department")[:8]
        else:
            res["teachers"] = Teacher.objects.approved().filter(name_q("")).select_related("user", "department")[:8]
        res["books"] = Book.objects.filter(Q(title__icontains=q) | Q(author__icontains=q))[:8]
        res["notices"] = notices_for(u).filter(Q(title__icontains=q) | Q(body__icontains=q))[:6]
    total = sum(len(v) for v in res.values())
    return render(request, "search.html", {"q": q, "res": res, "total": total})
