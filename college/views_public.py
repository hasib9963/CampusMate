from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import StudentRegisterForm, TeacherRegisterForm
from .models import Course, Department, Student, Teacher, User

REGISTER_FORMS = {"teacher": TeacherRegisterForm, "student": StudentRegisterForm}


def _approved(user):
    return user.is_authenticated and user.approval_status == User.APPROVED


def home(request):
    stats = {"students": Student.objects.approved().count(), "teachers": Teacher.objects.approved().count(),
             "departments": Department.objects.count(), "courses": Course.objects.count()}
    return render(request, "home.html", {"logged_in": _approved(request.user), "stats": stats})


def login_view(request):
    if _approved(request.user):
        return redirect("dashboard")
    if request.method == "POST":
        user = authenticate(request, username=request.POST.get("username"), password=request.POST.get("password"))
        if user is None:
            messages.error(request, "Invalid username or password.")
        elif user.approval_status == User.PENDING:
            messages.warning(request, "Your registration is still waiting for administrator approval.")
        elif user.approval_status == User.REJECTED:
            messages.error(request, "Your registration was rejected. Please contact the administrator.")
        else:
            login(request, user)
            nxt = request.GET.get("next", "")
            if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
                return redirect(nxt)
            return redirect("dashboard")
    return render(request, "login.html")


def register(request, role):
    if _approved(request.user):
        return redirect("dashboard")
    form = REGISTER_FORMS[role](request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Registration submitted! You can log in once the administrator approves your account.")
        return redirect("login")
    return render(request, "register.html", {"form": form, "role": role})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("home")
