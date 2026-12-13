import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.utils import timezone

from college.models import (AcademicYear, Assignment, Attendance, AttendanceRecord, Book, BookIssue, Course, Department, Event, Exam,
                            Invoice, LeaveRequest, Mark, Material, Notice, Payment, Room, SiteSettings, Student, Submission,
                            Teacher, Ticket, TimetableSlot, User)
from college.utils import notify

PW = "password123"

DEPTS = [("CSE", "Computer Science & Engineering"), ("EEE", "Electrical & Electronic Engineering"),
         ("BBA", "Business Administration"), ("ENG", "English Literature")]
TEACHERS = [("Margaret", "Hamilton"), ("Alan", "Turing"), ("Nikola", "Tesla"), ("Marie", "Curie"),
            ("Peter", "Drucker"), ("Adam", "Smith"), ("Virginia", "Woolf"), ("Noam", "Chomsky")]
COURSES = {
    "CSE": [["Programming Fundamentals", "Discrete Mathematics", "Digital Logic"], ["Data Structures", "Object-Oriented Programming", "Linear Algebra"]],
    "EEE": [["Circuit Analysis", "Engineering Physics", "Electrical Materials"], ["Electronics I", "Signals & Systems", "Engineering Mathematics"]],
    "BBA": [["Principles of Management", "Financial Accounting", "Business Communication"], ["Marketing Management", "Microeconomics", "Business Statistics"]],
    "ENG": [["Introduction to Literature", "English Grammar", "Academic Writing"], ["Poetry & Prose", "Linguistics", "World Drama"]],
}
FIRST = ["Emma", "Liam", "Olivia", "Noah", "Ava", "Ethan", "Sophia", "Mason", "Isabella", "Lucas", "Mia", "Logan",
         "Amelia", "Elijah", "Harper", "James", "Evelyn", "Benjamin", "Abigail", "Henry", "Emily", "Daniel", "Ella", "Jack"]
LAST = ["Wilson", "Carter", "Brooks", "Reed", "Foster", "Hayes", "Bennett", "Cooper", "Murphy", "Ward", "Torres", "Price",
        "Ramos", "Hughes", "Fisher", "Gray", "Webb", "Stone", "Dixon", "Ellis", "Knight", "Lane", "Mills", "Pierce"]
BOOKS = [("Introduction to Algorithms", "Cormen et al.", "Computer Science"), ("Clean Code", "Robert C. Martin", "Computer Science"),
         ("The Pragmatic Programmer", "Hunt & Thomas", "Computer Science"), ("Digital Design", "M. Morris Mano", "Engineering"),
         ("Fundamentals of Electric Circuits", "Alexander & Sadiku", "Engineering"), ("Principles of Marketing", "Philip Kotler", "Business"),
         ("The Intelligent Investor", "Benjamin Graham", "Business"), ("Good to Great", "Jim Collins", "Business"),
         ("Pride and Prejudice", "Jane Austen", "Literature"), ("Hamlet", "William Shakespeare", "Literature"), ("1984", "George Orwell", "Literature"),
         ("A Brief History of Time", "Stephen Hawking", "Science"), ("Calculus", "James Stewart", "Mathematics"), ("Linear Algebra Done Right", "Sheldon Axler", "Mathematics"),
         ("Thinking, Fast and Slow", "Daniel Kahneman", "Psychology"), ("Sapiens", "Yuval Noah Harari", "History")]


class Command(BaseCommand):
    help = "Create a demo college: admin / teacher1 / student1 (password: password123)."

    def handle(self, *args, **opts):
        if User.objects.filter(username="admin").exists():
            self.stdout.write("Demo data already exists.")
            return
        rnd = random.Random(11)
        today = timezone.localdate()
        now = timezone.now()

        site = SiteSettings.get()
        site.name, site.tagline = "Greenfield University", "Learn. Lead. Belong."
        site.address, site.phone, site.email = "1 University Avenue", "+1 555 0100", "office@greenfield.edu"
        site.save()
        admin = User.objects.create_superuser("admin", "admin@greenfield.edu", PW, first_name="Olivia", last_name="Admin")

        y = today.year if today.month >= 7 else today.year - 1
        AcademicYear.objects.create(name=f"{y-1}-{y}", start_date=date(y - 1, 9, 1), end_date=date(y, 6, 30))
        year = AcademicYear.objects.create(name=f"{y}-{y+1}", start_date=date(y, 9, 1), end_date=date(y + 1, 6, 30), is_current=True)
        rooms = [Room.objects.create(name=n, building=b, capacity=c) for n, b, c in
                 [("R101", "Main Block", 60), ("R102", "Main Block", 60), ("R201", "Science Block", 50), ("R202", "Science Block", 50),
                  ("Lab-1", "Tech Block", 30), ("Lab-2", "Tech Block", 30), ("Auditorium", "Main Block", 300)]]

        # departments & teachers
        depts, teachers_by_dept, tn = {}, {}, 0
        for code, name in DEPTS:
            d = Department.objects.create(code=code, name=name, description=f"The Department of {name}.")
            depts[code] = d
            teachers_by_dept[code] = []
            for i in range(2):
                tn += 1
                f, l = TEACHERS[tn - 1]
                u = User.objects.create_user(f"teacher{tn}", f"teacher{tn}@greenfield.edu", PW, first_name=f, last_name=l, role=User.TEACHER, phone=f"+1 555 02{tn:02d}")
                t = Teacher.objects.create(user=u, department=d, designation=["Professor", "Associate Professor"][i], qualification="PhD",
                                           joining_date=date(2015 + tn % 5, 8, 1), address="Faculty Quarters")
                t.employee_id = f"T-{code}-{t.pk:03d}"
                t.save()
                teachers_by_dept[code].append(t)
            d.head = teachers_by_dept[code][0]
            d.save()

        # courses + timetable
        all_courses = []
        cands = [(d, h) for h in (9, 10, 11, 12, 14, 15) for d in range(6)]
        for code, sems in COURSES.items():
            for si, names in enumerate(sems):
                sem = si + 1
                for k, nm in enumerate(names):
                    c = Course.objects.create(code=f"{code}{sem}0{k+1}", name=nm, department=depts[code], semester=sem, credits=3,
                                              teacher=teachers_by_dept[code][(sem + k) % 2], description=f"{nm}: concepts, practice and assessment.")
                    all_courses.append(c)
                    rnd.shuffle(cands)
                    placed, used = 0, set()
                    for d, h in cands:
                        if placed == 2:
                            break
                        if d in used:
                            continue
                        for room in rooms[:6]:
                            s = TimetableSlot(course=c, weekday=d, start_time=time(h, 0), end_time=time(h, 50), room=room)
                            try:
                                s.full_clean()
                            except ValidationError:
                                continue
                            s.save()
                            placed += 1
                            used.add(d)
                            break

        # students (student1-3: CSE sem1, student4-6: CSE sem2, ...)
        students, n = [], 0
        for code, _ in DEPTS:
            for sem in (1, 2):
                for _i in range(3):
                    f, l = FIRST[n], LAST[n]
                    n += 1
                    u = User.objects.create_user(f"student{n}", f"student{n}@greenfield.edu", PW, first_name=f, last_name=l, role=User.STUDENT, phone=f"+1 555 03{n:02d}")
                    s = Student.objects.create(user=u, department=depts[code], semester=sem, academic_year=year, gender="MF"[n % 2],
                                               date_of_birth=date(2005 - sem // 2, (n % 12) + 1, (n % 27) + 1), guardian_name=f"{l} Sr.",
                                               guardian_phone=f"+1 555 04{n:02d}", address="Campus Hostel")
                    s.roll_no = f"{code}-{year.start_date.year % 100:02d}-{s.pk:04d}"
                    s.save()
                    students.append(s)

        # attendance (last 5 weeks of scheduled classes)
        for c in all_courses:
            roster = list(c.students())
            for wd in {s.weekday for s in c.slots.all()}:
                for back in range(1, 36):
                    day = today - timedelta(days=back)
                    if day.weekday() != wd:
                        continue
                    att = Attendance.objects.create(course=c, date=day, taken_by=c.teacher.user)
                    for s in roster:
                        p = 0.62 if (s.user.username == "student1" and c.code == "CSE101") else 0.9
                        r = rnd.random()
                        AttendanceRecord.objects.create(attendance=att, student=s, status="P" if r < p - 0.05 else ("L" if r < p else "A"))

        # exams, marks, assignments, materials
        for idx, c in enumerate(all_courses):
            roster = list(c.students())
            quiz = Exam.objects.create(course=c, title="Quiz 1", kind="Quiz", date=today - timedelta(days=25), max_marks=20, results_published=True)
            mid = Exam.objects.create(course=c, title="Midterm", kind="Midterm", date=today - timedelta(days=10), start_time=time(10, 0), duration_minutes=90,
                                      room=rooms[idx % 4], max_marks=50, results_published=True)
            Exam.objects.create(course=c, title="Final Exam", kind="Final", date=today + timedelta(days=18 + idx % 6), start_time=time(10, 0),
                                duration_minutes=120, room=rooms[6], max_marks=100)
            for s in roster:
                strong = s.user.username == "student1"
                for e in (quiz, mid):
                    pct = rnd.uniform(0.85, 0.97) if strong else rnd.uniform(0.5, 0.95)
                    Mark.objects.create(exam=e, student=s, marks=round(e.max_marks * pct, 1))
            past = Assignment.objects.create(course=c, title="Problem Set 1", description="Solve the exercises from chapter 2 and submit your working.",
                                             due_at=now - timedelta(days=7), max_marks=10, created_by=c.teacher.user)
            nxt = Assignment.objects.create(course=c, title="Project Proposal", description="Submit a one-page proposal for your term project: goals, scope and timeline.",
                                            due_at=(now + timedelta(days=3 + idx % 5)).replace(hour=23, minute=59), max_marks=20, created_by=c.teacher.user)
            for s in roster:
                if rnd.random() < 0.85 and s.user.username != "student1":
                    Submission.objects.create(assignment=past, student=s, text="My solutions are attached in this answer.", submitted_at=now - timedelta(days=8),
                                              marks=round(rnd.uniform(6, 10), 1), feedback="Good work.", graded_at=now - timedelta(days=5))
                elif s.user.username == "student1":
                    Submission.objects.create(assignment=past, student=s, text="Complete solutions with working.", submitted_at=now - timedelta(days=8),
                                              marks=9, feedback="Excellent reasoning.", graded_at=now - timedelta(days=5))
                if rnd.random() < 0.3 and s.user.username != "student1":
                    Submission.objects.create(assignment=nxt, student=s, text="Draft proposal.", submitted_at=now - timedelta(hours=5))
            Material.objects.create(course=c, title=f"{c.name} — lecture slides", description="Week 1–4 slides", link="https://example.com/slides", uploaded_by=c.teacher.user)
            Material.objects.create(course=c, title="Recommended reading list", description="Chapters and papers for this course", link="https://example.com/reading", uploaded_by=c.teacher.user)

        # notices & events
        def notice(title, body, aud, by, prio="normal", pinned=False, dept=None, course=None):
            return Notice.objects.create(title=title, body=body, audience=aud, created_by=by, priority=prio, pinned=pinned, department=dept, course=course)
        notice("Welcome to the new semester", "Classes are in full swing. Please check your timetable and update your profile.\nWe wish everyone a productive term!", "all", admin, "important", True)
        notice("Final exam schedule published", "The final examination schedule is now on your calendar. Clear your dues before the exam week to receive admit cards.", "students", admin, "important")
        notice("Faculty meeting on Thursday", "All faculty members are requested to attend the academic council meeting at 3 pm in the Auditorium.", "teachers", admin)
        notice("Campus closed for the holiday", "The campus will remain closed on the public holiday. Library services resume the next working day.", "all", admin, "urgent")
        notice("Hackathon registration open", "The CSE department is hosting a 24-hour hackathon. Register with your department office.", "students", admin, dept=depts["CSE"])
        cse101 = Course.objects.get(code="CSE101")
        notice("Bring laptops to the next class", "We will run a hands-on session — please bring your laptops with the compiler installed.", "students", cse101.teacher.user,
               dept=depts["CSE"], course=cse101)
        for title, kind, off, length in [("Annual Sports Day", "event", 6, 0), ("Faculty Meeting", "meeting", 3, 0), ("Fee payment deadline", "deadline", 9, 0),
                                         ("Winter break", "holiday", 24, 9), ("Final exam period", "exam", 18, 8), ("Department Seminar", "event", -3, 0),
                                         ("Founders' Day", "holiday", 12, 0)]:
            Event.objects.create(title=title, kind=kind, start_date=today + timedelta(days=off), end_date=(today + timedelta(days=off + length)) if length else None,
                                 description=f"{title} at Greenfield University.")

        # leave & helpdesk
        LeaveRequest.objects.create(applicant=students[1].user, leave_type="Sick", from_date=today + timedelta(days=1), to_date=today + timedelta(days=2), reason="Fever and doctor's advice to rest.")
        LeaveRequest.objects.create(applicant=User.objects.get(username="teacher1"), leave_type="Casual", from_date=today - timedelta(days=12), to_date=today - timedelta(days=11),
                                    reason="Conference travel.", status=1, admin_remark="Approved — enjoy the conference.", reviewed_by=admin)
        LeaveRequest.objects.create(applicant=students[4].user, leave_type="Personal", from_date=today - timedelta(days=20), to_date=today - timedelta(days=19), reason="Family event.",
                                    status=2, admin_remark="Exam week — please reschedule.", reviewed_by=admin)
        Ticket.objects.create(user=students[0].user, category="Technical", subject="Library card not working", message="My library card is not scanning at the gate.",
                              reply="We have re-activated your card. Please try again.", resolved=True, replied_at=now - timedelta(days=2))
        Ticket.objects.create(user=students[2].user, category="Fees", subject="Question about scholarship adjustment", message="Could you confirm if my scholarship is applied to this semester's invoice?")
        Ticket.objects.create(user=User.objects.get(username="teacher2"), category="Facilities", subject="Projector in R102", message="The projector in R102 flickers during lectures.")

        # fees
        for i, s in enumerate(students):
            tuition = Invoice.objects.create(student=s, title=f"Tuition Fee — Semester {s.semester}", amount=Decimal("1200"), due_date=today + timedelta(days=9) if i % 5 else today - timedelta(days=5))
            lab = Invoice.objects.create(student=s, title="Library & Lab Fee", amount=Decimal("150"), due_date=today - timedelta(days=20))
            roll = i % 4
            if i == 0 or roll == 0:
                Payment.objects.create(invoice=tuition, amount=tuition.amount, method="bank", paid_on=today - timedelta(days=15), reference=f"TXN{1000+i}", received_by=admin)
            elif roll == 1:
                Payment.objects.create(invoice=tuition, amount=Decimal("600"), method="cash", paid_on=today - timedelta(days=6), received_by=admin)
            if roll != 3 or i == 0:
                Payment.objects.create(invoice=lab, amount=lab.amount, method="card", paid_on=today - timedelta(days=22), received_by=admin)

        # library
        books = [Book.objects.create(title=t, author=a, category=c, copies=rnd.choice([1, 2, 3]), isbn=f"978{rnd.randint(1000000000, 9999999999)}") for t, a, c in BOOKS]
        BookIssue.objects.create(book=books[0], borrower=students[0].user, issued_on=today - timedelta(days=5), due_on=today + timedelta(days=9))
        BookIssue.objects.create(book=books[1], borrower=students[1].user, issued_on=today - timedelta(days=25), due_on=today - timedelta(days=11))
        BookIssue.objects.create(book=books[8], borrower=students[18].user, issued_on=today - timedelta(days=30), due_on=today - timedelta(days=16),
                                 returned_on=today - timedelta(days=12), fine=Decimal("4.00"))
        BookIssue.objects.create(book=books[12], borrower=User.objects.get(username="teacher1"), issued_on=today - timedelta(days=3), due_on=today + timedelta(days=11))

        # pending registrations (for the approvals screen)
        u = User.objects.create_user("pending_student", "jordan@example.com", PW, first_name="Jordan", last_name="Lee", role=User.STUDENT, approval_status=User.PENDING)
        s = Student.objects.create(user=u, department=depts["CSE"], semester=1, academic_year=year, gender="O", guardian_name="Sam Lee")
        u = User.objects.create_user("pending_teacher", "sam@example.com", PW, first_name="Sam", last_name="Patel", role=User.TEACHER, approval_status=User.PENDING)
        Teacher.objects.create(user=u, department=depts["CSE"], designation="Lecturer", qualification="MSc")

        # a few notifications for the demo accounts
        s1, t1 = students[0].user, User.objects.get(username="teacher1")
        notify([s1], "Results published: CSE101 Midterm", "Open your results to see your marks and grade.", "/my/results/")
        notify([s1], "New assignment: CSE101 Project Proposal", "Due in a few days", "/assignments/")
        notify([s1], "Low attendance in CSE101", "Your attendance is below the minimum.", "/my/attendance/")
        notify([t1], "Submission received", "A student submitted CSE101 Project Proposal", "/assignments/")
        notify([admin], "New registration awaiting approval", "Jordan Lee (Student)", "/manage/approvals/")
        self.stdout.write(self.style.SUCCESS("Seeded. Logins (password 'password123'): admin, teacher1, student1"))
