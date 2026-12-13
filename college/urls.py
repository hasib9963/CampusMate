from django.urls import path, re_path

from . import (views_admin as adm, views_common as com, views_dashboard as dash, views_public as pub,
               views_student as stu, views_teacher as tea)

KEYS = "department|course|teacher|student|room|year|slot|event|book|invoice"

urlpatterns = [
    # public
    path("", pub.home, name="home"),
    path("login/", pub.login_view, name="login"),
    re_path(r"^register/(?P<role>teacher|student)/$", pub.register, name="register"),
    path("logout/", pub.logout_view, name="logout"),

    # everyone
    path("dashboard/", dash.dashboard, name="dashboard"),
    path("account/", com.profile, name="profile"),
    path("notifications/", com.notifications, name="notifications"),
    path("notifications/read-all/", com.notifications_read_all, name="notifications_read_all"),
    path("notifications/<int:pk>/open/", com.notification_open, name="notification_open"),
    path("notices/", com.notices, name="notices"),
    path("notices/new/", com.notice_add, name="notice_add"),
    path("notices/<int:pk>/delete/", com.notice_delete, name="notice_delete"),
    path("calendar/", com.calendar_view, name="calendar"),
    path("timetable/", com.timetable, name="timetable"),
    path("search/", com.search, name="search"),
    path("library/", com.library, name="library"),
    path("courses/", com.my_courses, name="my_courses"),
    path("courses/<int:pk>/", tea.course_detail, name="course_detail"),
    path("assignments/", com.assignments, name="assignments"),
    path("assignments/<int:pk>/", tea.assignment_detail, name="assignment_detail"),
    path("leave/", com.leave, name="leave"),
    path("helpdesk/", com.helpdesk, name="helpdesk"),

    # teacher / admin course tools
    path("courses/<int:course_id>/attendance/", tea.attendance_take, name="attendance_take"),
    path("courses/<int:course_id>/exams/new/", tea.exam_add, name="exam_add"),
    path("exams/<int:pk>/edit/", tea.exam_edit, name="exam_edit"),
    path("exams/<int:pk>/delete/", tea.exam_delete, name="exam_delete"),
    path("exams/<int:pk>/marks/", tea.exam_marks, name="exam_marks"),
    path("exams/<int:pk>/publish/", tea.exam_publish, name="exam_publish"),
    path("courses/<int:course_id>/assignments/new/", tea.assignment_add, name="assignment_add"),
    path("assignments/<int:pk>/edit/", tea.assignment_edit, name="assignment_edit"),
    path("assignments/<int:pk>/delete/", tea.assignment_delete, name="assignment_delete"),
    path("courses/<int:course_id>/materials/new/", tea.material_add, name="material_add"),
    path("materials/<int:pk>/delete/", tea.material_delete, name="material_delete"),

    # student
    path("my/attendance/", stu.my_attendance, name="my_attendance"),
    path("my/results/", stu.my_results, name="my_results"),
    path("my/fees/", stu.my_fees, name="my_fees"),
    path("students/<int:student_id>/report-card/", stu.report_card, name="report_card"),
    path("students/<int:pk>/profile/", stu.student_detail, name="student_detail"),
    path("receipts/<int:pk>/", stu.receipt, name="receipt"),

    # administration
    re_path(rf"^manage/(?P<key>{KEYS})/$", adm.crud_list, name="crud_list"),
    re_path(rf"^manage/(?P<key>{KEYS})/add/$", adm.crud_add, name="crud_add"),
    re_path(rf"^manage/(?P<key>{KEYS})/(?P<pk>\d+)/edit/$", adm.crud_edit, name="crud_edit"),
    re_path(rf"^manage/(?P<key>{KEYS})/(?P<pk>\d+)/delete/$", adm.crud_delete, name="crud_delete"),
    path("manage/approvals/", adm.approvals, name="hod_approvals"),
    path("manage/fees/", adm.fees_manage, name="fees_manage"),
    path("manage/fees/bulk/", adm.invoice_bulk, name="invoice_bulk"),
    path("manage/fees/<int:invoice_id>/pay/", adm.payment_add, name="payment_add"),
    path("manage/library/issue/", adm.book_issue, name="book_issue"),
    path("manage/library/issued/", adm.issued_books, name="issued_books"),
    path("manage/library/<int:pk>/return/", adm.book_return, name="book_return"),
    path("manage/leave/", adm.leave_manage, name="leave_manage"),
    path("manage/helpdesk/", adm.helpdesk_manage, name="helpdesk_manage"),
    path("manage/reports/", adm.reports, name="reports"),
    path("manage/tools/", adm.tools, name="tools"),
    path("manage/settings/", adm.site_settings, name="site_settings"),
]
