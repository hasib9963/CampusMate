from django import forms, template
from django.utils.html import format_html

register = template.Library()

CRUD_NAMES = {"crud_list", "crud_add", "crud_edit"}
PILLS = {
    "present": ("success", "check-circle-fill"), "absent": ("danger", "x-circle-fill"), "late": ("warning", "clock-fill"),
    "approved": ("success", "check-circle-fill"), "pending": ("warning", "hourglass-split"), "rejected": ("danger", "x-circle-fill"),
    "paid": ("success", "check-circle-fill"), "partial": ("info", "pie-chart-fill"), "due": ("warning", "hourglass-split"),
    "overdue": ("danger", "exclamation-circle-fill"), "resolved": ("success", "check-circle-fill"), "open": ("warning", "envelope-open-fill"),
    "published": ("success", "megaphone-fill"), "draft": ("secondary", "pencil-fill"), "graded": ("success", "patch-check-fill"),
    "submitted": ("info", "send-check-fill"), "missing": ("danger", "exclamation-triangle-fill"), "late submission": ("warning", "clock-fill"),
    "available": ("success", "check-circle-fill"), "returned": ("success", "arrow-return-left"), "borrowed": ("info", "book-half"),
    "urgent": ("danger", "exclamation-octagon-fill"), "important": ("warning", "exclamation-triangle-fill"), "normal": ("secondary", "info-circle-fill"),
    "current": ("success", "star-fill"),
}
ICONS = {
    "students": "mortarboard-fill", "teachers": "person-badge-fill", "departments": "building", "courses": "journal-bookmark-fill",
}


@register.simple_tag(takes_context=True)
def active(context, *targets):
    m = context["request"].resolver_match
    if not m:
        return ""
    for t in targets:
        if t.startswith("crud:"):
            if m.url_name in CRUD_NAMES and m.kwargs.get("key") == t[5:]:
                return "active"
        elif m.url_name == t:
            return "active"
    return ""


@register.filter
def cell(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return format_html('<i class="bi bi-{} text-{}"></i>', "check-circle-fill" if value else "dash-circle", "success" if value else "secondary")
    if isinstance(value, float):
        return f"{value:g}"
    key = str(value).strip().lower()
    if key in PILLS:
        tone, icon = PILLS[key]
        return format_html('<span class="pill pill-{}"><i class="bi bi-{}"></i>{}</span>', tone, icon, value)
    return value


@register.filter
def initials(value):
    parts = str(value).split()
    return ("".join(p[0] for p in parts[:2]) or "?").upper()


@register.filter
def is_wide(bound_field):
    return isinstance(bound_field.field.widget, forms.Textarea)


@register.filter
def money(value, symbol="$"):
    try:
        return f"{symbol}{float(value):,.2f}"
    except (TypeError, ValueError):
        return value


@register.filter
def pct_tone(value, threshold=75):
    """Progress-bar colour for an attendance/marks percentage."""
    if value is None:
        return "secondary"
    return "success" if value >= threshold else ("warning" if value >= threshold - 10 else "danger")


@register.filter
def get_item(d, key):
    return d.get(key)


@register.filter
def pill(value, tone="secondary"):
    return format_html('<span class="pill pill-{}">{}</span>', tone, value)
