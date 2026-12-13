from datetime import timedelta
from decimal import Decimal
from functools import reduce

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import admin_only
from .forms import (AcademicYearForm, BookForm, BulkInvoiceForm, CourseForm, DepartmentForm, EventForm, InvoiceForm, IssueBookForm,
                    PaymentForm, PromoteForm, RoomForm, SettingsForm, StudentForm, TeacherForm, TimetableSlotForm)
from .models import (AcademicYear, AttendanceRecord, Book, BookIssue, Course, Department, Event, Invoice, LeaveRequest, Mark, Payment,
                     Room, SiteSettings, Student, Teacher, Ticket, TimetableSlot, User)
from .utils import attendance_stats, csv_response, notify

DEPT_FILTER = {"department": "department_id"}


def _status(o):
    return o.user.get_approval_status_display()


# key -> config. cols() returns plain values (also used for CSV export).
CRUD = {
    "department": dict(
        model=Department, form=DepartmentForm, title="Departments", one="department", icon="building", search=["name", "code"],
        headers=["Code", "Name", "Head", "Teachers", "Students", "Courses"],
        cols=lambda o: [o.code, o.name, o.head, o.teacher_set.count(), o.student_set.count(), o.course_set.count()]),
    "course": dict(
        model=Course, form=CourseForm, title="Courses", one="course", icon="journal-bookmark-fill", search=["code", "name"],
        filters={"department": "department_id", "semester": "semester"}, select=["department", "teacher__user"],
        headers=["Code", "Course", "Department", "Sem", "Credits", "Teacher", "Students"],
        cols=lambda o: [o.code, o.name, o.department.code, o.semester, o.credits, o.teacher, o.students().count()],
        extra=lambda o: [{"label": "Open", "url": reverse("course_detail", args=[o.pk]), "icon": "box-arrow-up-right"}]),
    "teacher": dict(
        model=Teacher, form=TeacherForm, title="Teachers", one="teacher", icon="person-badge-fill", filters=DEPT_FILTER,
        search=["user__first_name", "user__last_name", "user__username", "employee_id"], select=["user", "department"],
        headers=["Name", "Employee ID", "Department", "Designation", "Email", "Phone", "Status"],
        cols=lambda o: [o.user.display_name, o.employee_id, o.department.code, o.designation, o.user.email, o.user.phone, _status(o)]),
    "student": dict(
        model=Student, form=StudentForm, title="Students", one="student", icon="mortarboard-fill", filters={"department": "department_id", "semester": "semester"},
        search=["user__first_name", "user__last_name", "user__username", "roll_no"], select=["user", "department", "academic_year"],
        headers=["Name", "Roll no", "Department", "Sem", "Batch", "Guardian phone", "Status"],
        cols=lambda o: [o.user.display_name, o.roll_no, o.department.code, o.semester, o.academic_year, o.guardian_phone, _status(o)],
        extra=lambda o: [{"label": "Profile", "url": reverse("student_detail", args=[o.pk]), "icon": "person-lines-fill"},
                         {"label": "Report card", "url": reverse("report_card", args=[o.pk]), "icon": "file-earmark-text"}]),
    "room": dict(model=Room, form=RoomForm, title="Rooms", one="room", icon="door-open", search=["name", "building"],
                 headers=["Room", "Building", "Capacity"], cols=lambda o: [o.name, o.building, o.capacity]),
    "year": dict(model=AcademicYear, form=AcademicYearForm, title="Academic years", one="academic year", icon="calendar3", search=["name"],
                 headers=["Year", "Starts", "Ends", "Current"], cols=lambda o: [o.name, o.start_date, o.end_date, "Current" if o.is_current else ""]),
    "slot": dict(
        model=TimetableSlot, form=TimetableSlotForm, title="Timetable slots", one="timetable slot", icon="clock-history", search=["course__code", "course__name"],
        filters={"department": "course__department_id", "semester": "course__semester"}, select=["course__department", "course__teacher__user", "room"],
        headers=["Course", "Day", "Time", "Room", "Teacher"],
        cols=lambda o: [o.course.code, o.get_weekday_display(), f"{o.start_time:%H:%M}–{o.end_time:%H:%M}", o.room, o.course.teacher]),
    "event": dict(model=Event, form=EventForm, title="Calendar events", one="event", icon="calendar-event", search=["title"],
                  headers=["Title", "Type", "Starts", "Ends"], cols=lambda o: [o.title, o.get_kind_display(), o.start_date, o.end_date]),
    "book": dict(
        model=Book, form=BookForm, title="Library books", one="book", icon="book", search=["title", "author", "isbn", "category"],
        headers=["Title", "Author", "ISBN", "Category", "Copies", "Available"],
        cols=lambda o: [o.title, o.author, o.isbn, o.category, o.copies, o.available],
        extra=lambda o: [{"label": "Issue", "url": f"{reverse('book_issue')}?book={o.pk}", "icon": "box-arrow-right"}]),
    "invoice": dict(model=Invoice, form=InvoiceForm, title="Invoices", one="invoice", icon="receipt", search=[], headers=[], cols=lambda o: []),
}


def _after(key):
    return reverse("fees_manage") if key == "invoice" else reverse("crud_list", args=[key])


@admin_only
def crud_list(request, key):
    if key == "invoice":
        return redirect("fees_manage")
    cfg = CRUD[key]
    qs = cfg["model"].objects.all()
    if cfg.get("select"):
        qs = qs.select_related(*cfg["select"])
    q = request.GET.get("q", "").strip()
    if q and cfg["search"]:
        qs = qs.filter(reduce(lambda a, b: a | b, (Q(**{f"{f}__icontains": q}) for f in cfg["search"])))
    applied = {}
    for param, lookup in cfg.get("filters", {}).items():
        v = request.GET.get(param, "")
        if v:
            qs = qs.filter(**{lookup: v})
        applied[param] = v
    if request.GET.get("export") == "csv":
        return csv_response(key + "s", cfg["headers"], [cfg["cols"](o) for o in qs])
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    rows = []
    for o in page:
        actions = list(cfg["extra"](o)) if cfg.get("extra") else []
        actions += [{"label": "Edit", "url": reverse("crud_edit", args=[key, o.pk]), "icon": "pencil-square"},
                    {"label": "Delete", "url": reverse("crud_delete", args=[key, o.pk]), "icon": "trash3", "post": True, "danger": True}]
        rows.append({"cells": cfg["cols"](o), "actions": actions})
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("export", None)
    return render(request, "list.html", {
        "title": cfg["title"], "headers": cfg["headers"], "rows": rows, "page": page, "total": page.paginator.count,
        "add_url": reverse("crud_add", args=[key]), "add_label": f"Add {cfg['one']}", "q": q, "has_search": bool(cfg["search"]),
        "filters": cfg.get("filters", {}), "applied": applied, "departments": Department.objects.all(), "semesters": range(1, 9),
        "qs": params.urlencode(), "export": True, "icon": cfg["icon"]})


def _form_view(request, key, instance=None):
    cfg = CRUD[key]
    form = cfg["form"](request.POST or None, request.FILES or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        if key == "invoice" and not instance:
            notify([obj.student.user], f"New invoice: {obj.title}", f"Amount {obj.amount} · due {obj.due_date:%d %b %Y}", reverse("my_fees"))
        messages.success(request, f"{cfg['one'].capitalize()} {'updated' if instance else 'added'} successfully.")
        return redirect(_after(key))
    return render(request, "form.html", {"title": f"{'Edit' if instance else 'Add'} {cfg['one']}", "form": form, "back_url": _after(key),
                                         "subtitle": "Fill in the details below and save."})


@admin_only
def crud_add(request, key):
    return _form_view(request, key)


@admin_only
def crud_edit(request, key, pk):
    return _form_view(request, key, get_object_or_404(CRUD[key]["model"], pk=pk))


@admin_only
@require_POST
def crud_delete(request, key, pk):
    obj = get_object_or_404(CRUD[key]["model"], pk=pk)
    try:
        (obj.user if key in ("teacher", "student") else obj).delete()
        messages.success(request, f"{CRUD[key]['one'].capitalize()} deleted.")
    except ProtectedError:
        messages.error(request, f"Cannot delete this {CRUD[key]['one']} because other records still depend on it.")
    return redirect(_after(key))


# ------------------------------------------------------------------ approvals
@admin_only
def approvals(request):
    if request.method == "POST":
        user = get_object_or_404(User, pk=request.POST["pk"], role__in=(User.TEACHER, User.STUDENT))
        approve = request.POST.get("action") == "approve"
        user.approval_status = User.APPROVED if approve else User.REJECTED
        user.save(update_fields=["approval_status"])
        if approve:
            notify([user], "Welcome to CampusMate!", "Your account has been approved. Explore your dashboard.", reverse("dashboard"))
        messages.success(request, f"{user.display_name} was {'approved' if approve else 'rejected'}.")
        return redirect("hod_approvals")
    users = (User.objects.filter(role__in=(User.TEACHER, User.STUDENT), approval_status__in=(User.PENDING, User.REJECTED))
             .select_related("student__department", "teacher__department").order_by("approval_status", "-date_joined"))
    rows = []
    for u in users:
        p = getattr(u, "student", None) or getattr(u, "teacher", None)
        detail = f"{p.department.code}" + (f" · Semester {p.semester}" if u.is_student else f" · {p.designation}") if p else "—"
        rows.append({"user": u, "detail": detail})
    return render(request, "approvals.html", {"rows": rows})


# ------------------------------------------------------------------ fees
@admin_only
def fees_manage(request):
    qs = Invoice.objects.select_related("student__user", "student__department").prefetch_related("payments")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(student__user__first_name__icontains=q) | Q(student__user__last_name__icontains=q) | Q(title__icontains=q)
                       | Q(student__roll_no__icontains=q))
    invoices = list(qs)
    billed, collected = sum(i.amount for i in invoices), sum(i.paid for i in invoices)
    status = request.GET.get("status", "")
    if status:
        invoices = [i for i in invoices if i.status.lower() == status]
    if request.GET.get("export") == "csv":
        return csv_response("invoices", ["Student", "Roll no", "Invoice", "Amount", "Paid", "Balance", "Due date", "Status"],
                            [[i.student, i.student.roll_no, i.title, i.amount, i.paid, i.balance, i.due_date, i.status] for i in invoices])
    page = Paginator(invoices, 15).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("export", None)
    return render(request, "fees_manage.html", {"page": page, "q": q, "status": status, "billed": billed, "collected": collected,
                                                "outstanding": billed - collected, "qs": params.urlencode()})


@admin_only
def payment_add(request, invoice_id):
    invoice = get_object_or_404(Invoice.objects.select_related("student__user"), pk=invoice_id)
    if invoice.balance <= 0:
        messages.info(request, "This invoice is already fully paid.")
        return redirect("fees_manage")
    form = PaymentForm(request.POST or None, invoice=invoice, initial={"amount": invoice.balance})
    if request.method == "POST" and form.is_valid():
        p = form.save(commit=False)
        p.invoice, p.received_by = invoice, request.user
        p.save()
        notify([invoice.student.user], f"Payment received: {p.amount}", f"{invoice.title} · receipt {p.receipt_no}", reverse("my_fees"))
        messages.success(request, f"Payment recorded ({p.receipt_no}).")
        return redirect("receipt", pk=p.pk)
    return render(request, "form.html", {"title": f"Record payment · {invoice.student}", "form": form, "back_url": reverse("fees_manage"),
                                         "subtitle": f"{invoice.title} — balance {invoice.balance}"})


@admin_only
def invoice_bulk(request):
    form = BulkInvoiceForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        students = Student.objects.approved().filter(department=d["department"])
        if d["semester"]:
            students = students.filter(semester=d["semester"])
        created = []
        for s in students.select_related("user"):
            if not Invoice.objects.filter(student=s, title=d["title"]).exists():
                created.append(Invoice.objects.create(student=s, title=d["title"], amount=d["amount"], due_date=d["due_date"]))
        notify([i.student.user for i in created], f"New invoice: {d['title']}", f"Amount {d['amount']} · due {d['due_date']:%d %b %Y}", reverse("my_fees"))
        messages.success(request, f"{len(created)} invoice(s) created.")
        return redirect("fees_manage")
    return render(request, "form.html", {"title": "Generate invoices in bulk", "form": form, "back_url": reverse("fees_manage"),
                                         "subtitle": "Creates one invoice per approved student (existing ones with the same title are skipped)."})


# ------------------------------------------------------------------ library
@admin_only
def book_issue(request):
    form = IssueBookForm(request.POST or None, initial={"book": request.GET.get("book"), "due_on": timezone.localdate() + timedelta(days=SiteSettings.get().library_loan_days)})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        BookIssue.objects.create(book=d["book"], borrower=d["borrower"], issued_on=d["issued_on"], due_on=d["due_on"])
        notify([d["borrower"]], f"Book issued: {d['book'].title}", f"Due back on {d['due_on']:%d %b %Y}", reverse("library"))
        messages.success(request, "Book issued.")
        return redirect("issued_books")
    return render(request, "form.html", {"title": "Issue a book", "form": form, "back_url": reverse("issued_books")})


@admin_only
def issued_books(request):
    flt = request.GET.get("show", "active")
    qs = BookIssue.objects.select_related("book", "borrower")
    today = timezone.localdate()
    if flt == "active":
        qs = qs.filter(returned_on__isnull=True)
    elif flt == "overdue":
        qs = qs.filter(returned_on__isnull=True, due_on__lt=today)
    page = Paginator(qs, 15).get_page(request.GET.get("page"))
    return render(request, "issued_books.html", {"page": page, "show": flt})


@admin_only
@require_POST
def book_return(request, pk):
    issue = get_object_or_404(BookIssue, pk=pk, returned_on__isnull=True)
    fine = issue.current_fine
    issue.returned_on, issue.fine = timezone.localdate(), fine
    issue.save()
    msg = f"Book returned. Late fine: {fine}" if fine else "Book returned."
    if fine:
        notify([issue.borrower], f"Late fine for “{issue.book.title}”", f"Fine: {fine}", reverse("library"))
    messages.success(request, msg)
    return redirect("issued_books")


# ------------------------------------------------------------------ leave & helpdesk
@admin_only
def leave_manage(request):
    if request.method == "POST":
        leave = get_object_or_404(LeaveRequest, pk=request.POST["pk"])
        approve = request.POST.get("action") == "approve"
        leave.status = LeaveRequest.APPROVED if approve else LeaveRequest.REJECTED
        leave.admin_remark, leave.reviewed_by = request.POST.get("remark", "").strip(), request.user
        leave.save()
        notify([leave.applicant], f"Leave {'approved' if approve else 'rejected'}", leave.admin_remark or f"{leave.from_date:%d %b} – {leave.to_date:%d %b}", reverse("leave"))
        messages.success(request, f"Leave {'approved' if approve else 'rejected'}.")
        return redirect("leave_manage")
    show = request.GET.get("show", "pending")
    qs = LeaveRequest.objects.select_related("applicant")
    if show == "pending":
        qs = qs.filter(status=0)
    return render(request, "leave_manage.html", {"leaves": qs, "show": show})


@admin_only
def helpdesk_manage(request):
    if request.method == "POST":
        t = get_object_or_404(Ticket, pk=request.POST["pk"])
        t.reply, t.resolved, t.replied_at = request.POST.get("reply", "").strip(), request.POST.get("resolved") == "1", timezone.now()
        t.save()
        notify([t.user], f"Reply to: {t.subject}", t.reply[:200], reverse("helpdesk"))
        messages.success(request, "Reply sent.")
        return redirect("helpdesk_manage")
    show = request.GET.get("show", "open")
    qs = Ticket.objects.select_related("user")
    if show == "open":
        qs = qs.filter(resolved=False)
    return render(request, "helpdesk_manage.html", {"tickets": qs, "show": show})


# ------------------------------------------------------------------ reports & tools
@admin_only
def reports(request):
    kind = request.GET.get("type", "attendance")
    dept, sem = request.GET.get("department", ""), request.GET.get("semester", "")
    threshold = SiteSettings.get().attendance_threshold
    headers, rows, title = [], [], ""
    if kind == "attendance":
        title = f"Attendance defaulters (below {threshold}%)"
        headers = ["Student", "Roll no", "Department", "Sem", "Classes", "Attended", "Attendance %"]
        students = Student.objects.approved().select_related("user", "department")
        if dept:
            students = students.filter(department_id=dept)
        if sem:
            students = students.filter(semester=sem)
        for s in students:
            st = attendance_stats(s)
            if st["total"] and st["percent"] < threshold:
                rows.append([s.user.display_name, s.roll_no, s.department.code, s.semester, st["total"], st["attended"], st["percent"]])
        rows.sort(key=lambda r: r[-1])
    elif kind == "fees":
        title = "Outstanding fees by student"
        headers = ["Student", "Roll no", "Department", "Invoices due", "Outstanding", "Oldest due date"]
        students = Student.objects.approved().select_related("user", "department")
        if dept:
            students = students.filter(department_id=dept)
        if sem:
            students = students.filter(semester=sem)
        for s in students:
            due = [i for i in s.invoices.all() if i.balance > 0]
            if due:
                rows.append([s.user.display_name, s.roll_no, s.department.code, len(due), sum(i.balance for i in due), min(i.due_date for i in due)])
        rows.sort(key=lambda r: -r[4])
    else:
        kind, title = "departments", "Department summary"
        headers = ["Department", "Students", "Teachers", "Courses", "Avg attendance %", "Avg result %"]
        for d in Department.objects.all():
            att = AttendanceRecord.objects.filter(student__department=d).aggregate(t=Count("id"), p=Count("id", filter=~Q(status="A")))
            res = Mark.objects.filter(student__department=d, exam__results_published=True).aggregate(g=Sum("marks"), m=Sum("exam__max_marks"))
            rows.append([d.name, d.student_set.count(), d.teacher_set.count(), d.course_set.count(),
                         round(100 * att["p"] / att["t"], 1) if att["t"] else None, round(100 * res["g"] / res["m"], 1) if res["m"] else None])
    if request.GET.get("export") == "csv":
        return csv_response(f"report-{kind}", headers, rows)
    params = request.GET.copy()
    params.pop("export", None)
    return render(request, "reports.html", {"kind": kind, "title": title, "headers": headers, "rows": rows, "dept": dept, "sem": sem,
                                            "departments": Department.objects.all(), "semesters": range(1, 9), "qs": params.urlencode()})


@admin_only
def tools(request):
    form = PromoteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d, frm = form.cleaned_data["department"], int(form.cleaned_data["from_semester"])
        students = list(Student.objects.approved().filter(department=d, semester=frm).select_related("user"))
        Student.objects.filter(pk__in=[s.pk for s in students]).update(semester=frm + 1)
        notify([s.user for s in students], f"Promoted to Semester {frm + 1}", f"{d.name} · congratulations!", reverse("dashboard"))
        messages.success(request, f"{len(students)} student(s) in {d.code} promoted to Semester {frm + 1}.")
        return redirect("tools")
    return render(request, "tools.html", {"form": form})


@admin_only
def site_settings(request):
    form = SettingsForm(request.POST or None, instance=SiteSettings.get())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("site_settings")
    return render(request, "form.html", {"title": "Institution settings", "form": form,
                                         "subtitle": "Branding, attendance rule, currency and library rules."})
