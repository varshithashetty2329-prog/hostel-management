from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    # Authentication, dashboards, and user management
    path('', include('accounts.urls')),
    # Room management and allotment
    path('rooms/', include('rooms.urls')),
    # Monthly fee billing, simulated payments, and receipts
    path('fees/', include('fees.urls')),
    # Student complaints and Warden resolution workflow
    path('complaints/', include('complaints.urls')),
    # Visitor check-in / check-out log
    path('visitors/', include('visitors.urls')),
    # Warden summary reports (printable)
    path('reports/', include('reports.urls')),
    # Daily food count (Breakfast, Lunch, Dinner) with 9 PM IST lock
    path('food/', include('food.urls')),
    # Biometric attendance (CSV upload, API/Demo fetch, absent emails)
    path('attendance/', include('attendance.urls')),
]
