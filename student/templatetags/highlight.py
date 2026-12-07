from django import template
import re

register = template.Library()

@register.filter
def highlight(text, search):
    if not search:
        return text

    pattern = re.compile(re.escape(search), re.IGNORECASE)
    return pattern.sub(
        lambda m: f'<span class="highlight">{m.group()}</span>',
        str(text)
    )
