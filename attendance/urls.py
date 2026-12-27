from django.urls import path

from . import views

app_name = 'attendance'

urlpatterns = [
    path('', views.attendance_list, name='list'),
    path('upload-csv/', views.upload_csv, name='upload_csv'),
    path('fetch-api/', views.fetch_api, name='fetch_api'),
    path('send-absent-emails/', views.send_absent_emails, name='send_absent_emails'),
    path('sample-csv/', views.download_sample_csv, name='sample_csv'),
    path('my-attendance/', views.my_attendance, name='my_attendance'),
]
