from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from . import models

admin.site.register(models.User, UserAdmin)
for m in (models.SiteSettings, models.AcademicYear, models.Department, models.Teacher, models.Student, models.Course,
          models.Room, models.TimetableSlot, models.Attendance, models.AttendanceRecord, models.Exam, models.Mark,
          models.Assignment, models.Submission, models.Material, models.Notice, models.Event, models.Notification,
          models.LeaveRequest, models.Ticket, models.Invoice, models.Payment, models.Book, models.BookIssue):
    admin.site.register(m)
