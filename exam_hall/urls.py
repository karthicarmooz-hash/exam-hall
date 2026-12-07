from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('student.urls')),  # All student URLs handled here
]

# ⚠️ DO NOT serve static via Django in production
# On PythonAnywhere, configure /static/ in the Web tab to point to STATIC_ROOT
