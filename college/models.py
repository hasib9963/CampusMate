from decimal import Decimal

from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Sum
from django.utils import timezone


# ======================================================================
# Accounts & institution
# ======================================================================
class CampusUserManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra):
        extra.setdefault("role", User.ADMIN)
        return super().create_superuser(username, email, password, **extra)


class User(AbstractUser):
    ADMIN, TEACHER, STUDENT = 1, 2, 3
    ROLES = ((ADMIN, "Administrator"), (TEACHER, "Teacher"), (STUDENT, "Student"))
    PENDING, APPROVED, REJECTED = 0, 1, 2
    APPROVAL = ((PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected"))

    role = models.PositiveSmallIntegerField(choices=ROLES, default=STUDENT)
    approval_status = models.PositiveSmallIntegerField(choices=APPROVAL, default=APPROVED)
    phone = models.CharField(max_length=30, blank=True)
    photo = models.ImageField(upload_to="photos/", blank=True)

    objects = CampusUserManager()

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def is_admin(self):
        return self.role == self.ADMIN

    @property
    def is_teacher(self):
        return self.role == self.TEACHER

    @property
    def is_student(self):
        return self.role == self.STUDENT


class SiteSettings(models.Model):
    """Single-row institution settings, editable by the administrator."""
    name = models.CharField("Institution name", max_length=150, default="CampusMate College")
    tagline = models.CharField(max_length=200, default="Your campus, organised.", blank=True)
    address = models.CharField(max_length=250, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    currency = models.CharField("Currency symbol", max_length=6, default="$")
    attendance_threshold = models.PositiveSmallIntegerField("Minimum attendance %", default=75)
    library_loan_days = models.PositiveSmallIntegerField("Library loan period (days)", default=14)
    library_fine_per_day = models.DecimalField("Library fine per day", max_digits=6, decimal_places=2, default=Decimal("1.00"))

    class Meta:
        verbose_name_plural = "Site settings"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.name


class ProfileQuerySet(models.QuerySet):
    def approved(self):
        return self.filter(user__approval_status=User.APPROVED)


class AcademicYear(models.Model):
    name = models.CharField(max_length=20, unique=True, help_text="e.g. 2025-2026")
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date"]

    def save(self, *a, **kw):
        super().save(*a, **kw)
        if self.is_current:
            AcademicYear.objects.exclude(pk=self.pk).update(is_current=False)

    def __str__(self):
        return self.name


SEMESTERS = [(i, f"Semester {i}") for i in range(1, 9)]


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=10, unique=True)
    description = models.TextField(blank=True)
    head = models.ForeignKey("Teacher", null=True, blank=True, on_delete=models.SET_NULL, related_name="headed_departments",
                             verbose_name="Head of department")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Teacher(models.Model):
    DESIGNATIONS = [(d, d) for d in ("Professor", "Associate Professor", "Assistant Professor", "Lecturer", "Lab Instructor")]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="teacher")
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    employee_id = models.CharField(max_length=30, unique=True, blank=True, null=True)
    designation = models.CharField(max_length=40, choices=DESIGNATIONS, default="Lecturer")
    qualification = models.CharField(max_length=150, blank=True)
    joining_date = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True)

    objects = ProfileQuerySet.as_manager()

    class Meta:
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self):
        return self.user.display_name


class Student(models.Model):
    GENDERS = (("M", "Male"), ("F", "Female"), ("O", "Other"))
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student")
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Batch / admission year")
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS, default=1)
    roll_no = models.CharField(max_length=30, unique=True, blank=True, null=True)
    gender = models.CharField(max_length=1, choices=GENDERS, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    guardian_name = models.CharField(max_length=120, blank=True)
    guardian_phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)

    objects = ProfileQuerySet.as_manager()

    class Meta:
        ordering = ["user__first_name", "user__last_name"]

    def __str__(self):
        return self.user.display_name


# ======================================================================
# Academics
# ======================================================================
class Course(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    department = models.ForeignKey(Department, on_delete=models.PROTECT)
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS, default=1)
    credits = models.PositiveSmallIntegerField(default=3)
    teacher = models.ForeignKey(Teacher, null=True, blank=True, on_delete=models.SET_NULL, related_name="courses")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["department__code", "semester", "code"]

    def students(self):
        """Roster: approved students of the course's department and semester."""
        return Student.objects.approved().filter(department=self.department, semester=self.semester).select_related("user")

    def __str__(self):
        return f"{self.code} · {self.name}"


class Room(models.Model):
    name = models.CharField(max_length=50, unique=True)
    building = models.CharField(max_length=80, blank=True)
    capacity = models.PositiveSmallIntegerField(default=40)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TimetableSlot(models.Model):
    DAYS = [(0, "Monday"), (1, "Tuesday"), (2, "Wednesday"), (3, "Thursday"), (4, "Friday"), (5, "Saturday"), (6, "Sunday")]
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="slots")
    weekday = models.PositiveSmallIntegerField(choices=DAYS)
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.ForeignKey(Room, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["weekday", "start_time"]

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError("End time must be after the start time.")
        if not (self.course_id and self.start_time and self.end_time and self.weekday is not None):
            return
        clash = (TimetableSlot.objects.filter(weekday=self.weekday, start_time__lt=self.end_time, end_time__gt=self.start_time)
                 .exclude(pk=self.pk).select_related("course", "room"))
        c = self.course
        for o in clash:
            if c.teacher_id and o.course.teacher_id == c.teacher_id:
                raise ValidationError(f"Clash: {c.teacher} already teaches {o.course.code} at this time.")
            if self.room_id and o.room_id == self.room_id:
                raise ValidationError(f"Clash: room {self.room} is already booked for {o.course.code}.")
            if o.course.department_id == c.department_id and o.course.semester == c.semester:
                raise ValidationError(f"Clash: {o.course.code} is already scheduled for the same semester at this time.")

    def __str__(self):
        return f"{self.course.code} {self.get_weekday_display()} {self.start_time:%H:%M}"


class Attendance(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="attendance_sessions")
    date = models.DateField()
    taken_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        unique_together = ("course", "date")
        ordering = ["-date"]


class AttendanceRecord(models.Model):
    PRESENT, ABSENT, LATE = "P", "A", "L"
    STATUS = ((PRESENT, "Present"), (ABSENT, "Absent"), (LATE, "Late"))
    attendance = models.ForeignKey(Attendance, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="attendance_records")
    status = models.CharField(max_length=1, choices=STATUS, default=PRESENT)

    class Meta:
        unique_together = ("attendance", "student")


class Exam(models.Model):
    KINDS = [(k, k) for k in ("Quiz", "Midterm", "Final", "Lab", "Project", "Viva")]
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="exams")
    title = models.CharField(max_length=120)
    kind = models.CharField(max_length=20, choices=KINDS, default="Quiz")
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    duration_minutes = models.PositiveSmallIntegerField(null=True, blank=True)
    room = models.ForeignKey(Room, null=True, blank=True, on_delete=models.SET_NULL)
    max_marks = models.FloatField(default=100)
    results_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["date", "start_time"]

    def clean(self):
        if self.max_marks is not None and self.max_marks <= 0:
            raise ValidationError({"max_marks": "Maximum marks must be positive."})

    def __str__(self):
        return f"{self.course.code} {self.title}"


class Mark(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="marks")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="marks")
    marks = models.FloatField()

    class Meta:
        unique_together = ("exam", "student")


class Assignment(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="assignments")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    due_at = models.DateTimeField("Due date & time")
    max_marks = models.FloatField(default=10)
    attachment = models.FileField(upload_to="assignments/", blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at"]

    def __str__(self):
        return f"{self.course.code} · {self.title}"


class Submission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="submissions")
    file = models.FileField(upload_to="submissions/", blank=True)
    text = models.TextField(blank=True)
    submitted_at = models.DateTimeField(default=timezone.now)
    marks = models.FloatField(null=True, blank=True)
    feedback = models.TextField(blank=True)
    graded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("assignment", "student")

    @property
    def is_late(self):
        return self.submitted_at > self.assignment.due_at


class Material(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="materials")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to="materials/", blank=True)
    link = models.URLField(blank=True)
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def clean(self):
        if not self.file and not self.link:
            raise ValidationError("Provide a file or a link.")


# ======================================================================
# Communication
# ======================================================================
class Notice(models.Model):
    ALL, TEACHERS, STUDENTS = "all", "teachers", "students"
    AUDIENCES = ((ALL, "Everyone"), (TEACHERS, "Teachers"), (STUDENTS, "Students"))
    PRIORITIES = (("normal", "Normal"), ("important", "Important"), ("urgent", "Urgent"))
    title = models.CharField(max_length=200)
    body = models.TextField()
    audience = models.CharField(max_length=10, choices=AUDIENCES, default=ALL)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.CASCADE, help_text="Leave empty for all departments")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.CASCADE)
    priority = models.CharField(max_length=10, choices=PRIORITIES, default="normal")
    pinned = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pinned", "-created_at"]


class Event(models.Model):
    KINDS = (("holiday", "Holiday"), ("exam", "Exam period"), ("event", "Event"), ("deadline", "Deadline"), ("meeting", "Meeting"))
    title = models.CharField(max_length=150)
    kind = models.CharField(max_length=10, choices=KINDS, default="event")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["start_date"]

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError("End date cannot be before the start date.")


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=300, blank=True)
    link = models.CharField(max_length=200, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class LeaveRequest(models.Model):
    TYPES = [(t, t) for t in ("Sick", "Casual", "Personal", "Family", "Other")]
    PENDING, APPROVED, REJECTED = 0, 1, 2
    STATUS = ((PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected"))
    applicant = models.ForeignKey(User, on_delete=models.CASCADE, related_name="leaves")
    leave_type = models.CharField(max_length=20, choices=TYPES, default="Casual")
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.TextField()
    status = models.PositiveSmallIntegerField(choices=STATUS, default=PENDING)
    admin_remark = models.CharField(max_length=250, blank=True)
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def days(self):
        return (self.to_date - self.from_date).days + 1

    def clean(self):
        if self.from_date and self.to_date and self.to_date < self.from_date:
            raise ValidationError("The end date cannot be before the start date.")


class Ticket(models.Model):
    CATEGORIES = [(c, c) for c in ("Academic", "Fees", "Facilities", "Technical", "Other")]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tickets")
    category = models.CharField(max_length=20, choices=CATEGORIES, default="Academic")
    subject = models.CharField(max_length=150)
    message = models.TextField()
    reply = models.TextField(blank=True)
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    replied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["resolved", "-created_at"]


# ======================================================================
# Finance & library
# ======================================================================
class Invoice(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="invoices")
    title = models.CharField(max_length=150)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-due_date", "-id"]

    @property
    def paid(self):
        return self.payments.aggregate(s=Sum("amount"))["s"] or Decimal("0")

    @property
    def balance(self):
        return self.amount - self.paid

    @property
    def status(self):
        if self.balance <= 0:
            return "Paid"
        if self.due_date < timezone.localdate():
            return "Overdue"
        return "Partial" if self.paid > 0 else "Due"


class Payment(models.Model):
    METHODS = (("cash", "Cash"), ("bank", "Bank transfer"), ("card", "Card"), ("mobile", "Mobile payment"))
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=10, choices=METHODS, default="cash")
    paid_on = models.DateField(default=timezone.localdate)
    reference = models.CharField(max_length=80, blank=True)
    received_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_on", "-id"]

    @property
    def receipt_no(self):
        return f"RCPT-{self.pk:06d}"


class Book(models.Model):
    title = models.CharField(max_length=200)
    author = models.CharField(max_length=150)
    isbn = models.CharField("ISBN", max_length=20, blank=True)
    category = models.CharField(max_length=80, blank=True)
    copies = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["title"]

    @property
    def available(self):
        return self.copies - self.issues.filter(returned_on__isnull=True).count()

    def __str__(self):
        return f"{self.title} — {self.author}"


class BookIssue(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="issues")
    borrower = models.ForeignKey(User, on_delete=models.CASCADE, related_name="borrowed")
    issued_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    returned_on = models.DateField(null=True, blank=True)
    fine = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal("0"))

    class Meta:
        ordering = ["returned_on", "due_on"]

    @property
    def is_overdue(self):
        return self.returned_on is None and self.due_on < timezone.localdate()

    @property
    def current_fine(self):
        if self.returned_on:
            return self.fine
        days = max((timezone.localdate() - self.due_on).days, 0)
        return days * SiteSettings.get().library_fine_per_day
