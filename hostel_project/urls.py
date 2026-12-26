from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    # Authentication, dashboards, and user management
    path('', include('accounts.urls')),
]
