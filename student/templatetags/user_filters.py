# app/templatetags/user_filters.py
from django import template
from ..views import is_teacher, is_student

register = template.Library()

@register.filter
def is_teacher_filter(user):
    return is_teacher(user)

@register.filter
def is_student_filter(user):
    return is_student(user)
