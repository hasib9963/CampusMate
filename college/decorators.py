from functools import wraps

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect

from .models import User


def role_required(*roles):
    """Logged-in, admin-approved users whose role is in `roles` (any role if none given)."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            u = request.user
            if u.approval_status != User.APPROVED:
                logout(request)
                return redirect("login")
            if roles and u.role not in roles:
                messages.error(request, "You don't have access to that page.")
                return redirect("dashboard")
            return view(request, *args, **kwargs)
        return login_required(wrapper)
    return decorator


admin_only = role_required(User.ADMIN)
teacher_only = role_required(User.TEACHER)
student_only = role_required(User.STUDENT)
staff_roles = role_required(User.ADMIN, User.TEACHER)
any_role = role_required()
