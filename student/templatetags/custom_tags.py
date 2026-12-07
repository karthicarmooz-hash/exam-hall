# student/templatetags/custom_tags.py
from django import template
register = template.Library()

@register.filter
def is_teacher(user):
    return user.is_superuser or user.groups.filter(name="Teacher").exists()
