from datetime import timedelta
from decimal import Decimal

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from .models import (AcademicYear, Assignment, Book, Course, Department, Event, Exam, Invoice, LeaveRequest, Material,
                     Notice, Payment, Room, SiteSettings, Student, Teacher, TimetableSlot, Ticket, User)

DT_FORMAT = "%Y-%m-%dT%H:%M"


def style(form):
    """Bootstrap classes + native date/time pickers for every field."""
    for f in form.fields.values():
        if isinstance(f, forms.DateTimeField):
            f.widget = forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DT_FORMAT)
            f.input_formats = [DT_FORMAT, "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"]
        elif isinstance(f, forms.DateField):
            f.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
        elif isinstance(f, forms.TimeField):
            f.widget = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
        w = f.widget
        if isinstance(w, forms.Textarea):
            w.attrs["rows"] = 3
        if isinstance(w, forms.CheckboxInput):
            w.attrs["class"] = "form-check-input"
        elif isinstance(w, forms.Select):
            w.attrs["class"] = "form-select"
        else:
            w.attrs["class"] = "form-control"


class BSForm(forms.Form):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        style(self)


class BSModelForm(forms.ModelForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        style(self)


# ---------------- simple model forms ----------------
class DepartmentForm(BSModelForm):
    class Meta:
        model = Department
        fields = ["name", "code", "head", "description"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        qs = Teacher.objects.approved().select_related("user")
        if self.instance.pk:
            qs = qs.filter(department=self.instance)
        else:
            qs = qs.none()
        self.fields["head"].queryset = qs
        self.fields["head"].help_text = "Available after the department has teachers."


class CourseForm(BSModelForm):
    class Meta:
        model = Course
        fields = ["code", "name", "department", "semester", "credits", "teacher", "description"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["teacher"].queryset = Teacher.objects.approved().select_related("user")

    def clean_credits(self):
        c = self.cleaned_data["credits"]
        if not 1 <= c <= 6:
            raise forms.ValidationError("Credits must be between 1 and 6.")
        return c


class RoomForm(BSModelForm):
    class Meta:
        model = Room
        fields = ["name", "building", "capacity"]


class AcademicYearForm(BSModelForm):
    class Meta:
        model = AcademicYear
        fields = ["name", "start_date", "end_date", "is_current"]

    def clean(self):
        d = super().clean()
        if d.get("start_date") and d.get("end_date") and d["end_date"] <= d["start_date"]:
            raise forms.ValidationError("The end date must be after the start date.")
        return d


class TimetableSlotForm(BSModelForm):
    class Meta:
        model = TimetableSlot
        fields = ["course", "weekday", "start_time", "end_time", "room"]


class EventForm(BSModelForm):
    class Meta:
        model = Event
        fields = ["title", "kind", "start_date", "end_date", "description"]


class BookForm(BSModelForm):
    class Meta:
        model = Book
        fields = ["title", "author", "isbn", "category", "copies"]


class InvoiceForm(BSModelForm):
    class Meta:
        model = Invoice
        fields = ["student", "title", "amount", "due_date"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["student"].queryset = Student.objects.approved().select_related("user")

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a <= 0:
            raise forms.ValidationError("Amount must be greater than zero.")
        return a


class ExamForm(BSModelForm):
    class Meta:
        model = Exam
        fields = ["title", "kind", "date", "start_time", "duration_minutes", "room", "max_marks"]


class AssignmentForm(BSModelForm):
    class Meta:
        model = Assignment
        fields = ["title", "description", "due_at", "max_marks", "attachment"]


class MaterialForm(BSModelForm):
    class Meta:
        model = Material
        fields = ["title", "description", "file", "link"]


class LeaveForm(BSModelForm):
    class Meta:
        model = LeaveRequest
        fields = ["leave_type", "from_date", "to_date", "reason"]


class TicketForm(BSModelForm):
    class Meta:
        model = Ticket
        fields = ["category", "subject", "message"]


class SettingsForm(BSModelForm):
    class Meta:
        model = SiteSettings
        fields = ["name", "tagline", "address", "phone", "email", "currency", "attendance_threshold",
                  "library_loan_days", "library_fine_per_day"]


class ProfileForm(BSModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "photo"]


class NoticeAdminForm(BSModelForm):
    class Meta:
        model = Notice
        fields = ["title", "body", "audience", "department", "priority", "pinned"]


class NoticeTeacherForm(BSModelForm):
    """Teachers post to the students of one of their courses."""
    class Meta:
        model = Notice
        fields = ["course", "title", "body", "priority"]

    def __init__(self, *a, teacher=None, **kw):
        super().__init__(*a, **kw)
        self.fields["course"].queryset = Course.objects.filter(teacher=teacher)
        self.fields["course"].required = True


class PaymentForm(BSModelForm):
    class Meta:
        model = Payment
        fields = ["amount", "method", "paid_on", "reference"]

    def __init__(self, *a, invoice=None, **kw):
        super().__init__(*a, **kw)
        self.invoice = invoice

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a <= 0:
            raise forms.ValidationError("Amount must be greater than zero.")
        if self.invoice is not None and a > self.invoice.balance:
            raise forms.ValidationError(f"Amount exceeds the outstanding balance ({self.invoice.balance}).")
        return a


class BulkInvoiceForm(BSForm):
    department = forms.ModelChoiceField(Department.objects.all())
    semester = forms.ChoiceField(choices=[("", "All semesters")] + [(i, f"Semester {i}") for i in range(1, 9)], required=False)
    title = forms.CharField(max_length=150, help_text="e.g. Tuition Fee — Semester 3")
    amount = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    due_date = forms.DateField(initial=lambda: timezone.localdate() + timedelta(days=30))


class IssueBookForm(BSForm):
    book = forms.ModelChoiceField(Book.objects.all())
    borrower = forms.ModelChoiceField(User.objects.none(), help_text="Students and teachers")
    issued_on = forms.DateField(initial=timezone.localdate)
    due_on = forms.DateField()

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["borrower"].queryset = User.objects.filter(
            role__in=(User.TEACHER, User.STUDENT), approval_status=User.APPROVED).order_by("first_name", "username")
        self.fields["borrower"].label_from_instance = lambda u: f"{u.display_name} ({u.get_role_display()} · {u.username})"

    def clean(self):
        d = super().clean()
        book = d.get("book")
        if book and book.available <= 0:
            raise forms.ValidationError("No copies of this book are currently available.")
        if d.get("issued_on") and d.get("due_on") and d["due_on"] < d["issued_on"]:
            raise forms.ValidationError("The due date cannot be before the issue date.")
        return d


class PromoteForm(BSForm):
    department = forms.ModelChoiceField(Department.objects.all())
    from_semester = forms.ChoiceField(choices=[(i, f"Semester {i}") for i in range(1, 8)], label="Promote students from")


# ---------------- user + profile forms (admin creates / registration) ----------------
class UserProfileForm(BSModelForm):
    role = None
    approval_status = User.APPROVED
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    username = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=30, required=False)
    password = forms.CharField(widget=forms.PasswordInput(render_value=False), required=False)
    field_order = ["first_name", "last_name", "username", "email", "phone", "password", "confirm_password"]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["password"].required = not self.instance.pk
        if self.instance.pk:
            self.fields["password"].help_text = "Leave blank to keep the current password."
            u = self.instance.user
            for n in ("first_name", "last_name", "username", "email", "phone"):
                self.fields[n].initial = getattr(u, n)

    def clean_username(self):
        username = self.cleaned_data["username"]
        qs = User.objects.filter(username=username)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.user_id)
        if qs.exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def save(self, commit=True):
        d = self.cleaned_data
        user = self.instance.user if self.instance.pk else User(role=self.role, approval_status=self.approval_status)
        for n in ("first_name", "last_name", "username", "email", "phone"):
            setattr(user, n, d[n])
        if d["password"]:
            user.set_password(d["password"])
        user.save()
        profile = super().save(commit=False)
        profile.user = user
        profile.save()
        self.assign_id(profile)
        return profile

    def assign_id(self, profile):
        raise NotImplementedError


class TeacherForm(UserProfileForm):
    role = User.TEACHER

    class Meta:
        model = Teacher
        fields = ["department", "designation", "qualification", "joining_date", "address"]

    def assign_id(self, p):
        if not p.employee_id:
            p.employee_id = f"T-{p.department.code}-{p.pk:03d}"
            p.save(update_fields=["employee_id"])


class StudentForm(UserProfileForm):
    role = User.STUDENT

    class Meta:
        model = Student
        fields = ["department", "semester", "academic_year", "gender", "date_of_birth", "guardian_name", "guardian_phone", "address"]

    def assign_id(self, p):
        if not p.roll_no:
            p.roll_no = f"{p.department.code}-{timezone.localdate().year % 100:02d}-{p.pk:04d}"
            p.save(update_fields=["roll_no"])


class RegisterMixin(forms.Form):
    """Adds confirm-password + password validation; new accounts start as Pending."""
    confirm_password = forms.CharField(widget=forms.PasswordInput(render_value=False))
    approval_status = User.PENDING

    def clean(self):
        d = super().clean()
        pw, confirm = d.get("password"), d.get("confirm_password")
        if pw and confirm and pw != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        elif pw:
            try:
                validate_password(pw)
            except forms.ValidationError as e:
                self.add_error("password", e)
        return d


class TeacherRegisterForm(RegisterMixin, TeacherForm):
    class Meta(TeacherForm.Meta):
        fields = ["department", "designation", "qualification", "address"]


class StudentRegisterForm(RegisterMixin, StudentForm):
    class Meta(StudentForm.Meta):
        fields = ["department", "semester", "academic_year", "gender", "date_of_birth", "guardian_name", "guardian_phone", "address"]
