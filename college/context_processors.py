from .models import SiteSettings, User


def globals(request):
    ctx = {"site": SiteSettings.get()}
    u = request.user
    if u.is_authenticated:
        ctx["unread_count"] = u.notifications.filter(is_read=False).count()
        ctx["recent_notifications"] = list(u.notifications.all()[:6])
        if u.role == User.ADMIN:
            ctx["pending_approvals"] = User.objects.filter(
                approval_status=User.PENDING, role__in=(User.TEACHER, User.STUDENT)).count()
    return ctx
