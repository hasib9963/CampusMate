# CampusMate — college management & daily companion

One web app for **Administrators, Teachers and Students**: timetable, attendance, assignments, exams & results,
fees, library, notices, calendar, leave, helpdesk, reports — with notifications, search and light/dark mode.

## Run it
```bash
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo        # optional: a full demo college
python manage.py runserver        # http://127.0.0.1:8000/
```
Demo logins (password `password123`): `admin`, `teacher1`, `student1` (more: `teacher2…8`, `student2…24`).
Real admin: `python manage.py createsuperuser` (automatically gets the Administrator role).
Run the tests: `python manage.py test` (36 tests).

## What each role gets
**Administrator** — KPI dashboard (students, teachers, attendance trend, fee collection, "needs attention" list) · registration approvals ·
departments, courses, teachers, students (search, filters, CSV export) · timetable builder with clash detection · rooms, academic years, calendar events ·
notices with targeting · fees (bulk invoices, payments, printable receipts, dues) · library (catalogue, issue/return, automatic late fines) ·
leave & helpdesk handling · reports (attendance defaulters, fee dues, department summary) · semester promotion · institution settings.

**Teacher** — today's classes with "pending attendance" alerts · course hub (roster with attendance %, exams, assignments, materials) ·
take/update attendance (Present/Late/Absent, auto-warns students below the minimum) · schedule exams, enter marks, publish results ·
create assignments, grade submissions with feedback · share materials · post notices to a class · leave, helpdesk, library.

**Student** — today's classes, due assignments, upcoming exams, attendance warnings · attendance per course ("you can miss N more classes") ·
published results, grades, CGPA & printable report card · submit assignments (late detection) · materials · fees, payment history, receipts ·
library loans & fines · notices, calendar, timetable, leave, helpdesk.

**Everyone** — in-app notifications (bell), global search, profile photo & password change, dark mode, responsive layout, printable pages.

## Structure
`college/models.py` data model · `utils.py` grades/CGPA/attendance/notification logic · `views_*.py` per area ·
`forms.py` · `templates/` · `static/css/style.css` design system · `management/commands/seed_demo.py`.
Grades use a standard 4.0 scale (edit `GRADE_SCALE` in `utils.py`). Currency, attendance minimum and library rules are editable in Settings.

Before deploying: set a real `SECRET_KEY`, `DEBUG=False`, `ALLOWED_HOSTS`, configure media/static serving and a production database.
# CampusMate
# CampusMate
