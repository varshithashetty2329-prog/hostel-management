from django.urls import path

from . import views

app_name = 'complaints'

urlpatterns = [
    path('', views.complaint_list, name='complaint_list'),
    path('my-complaints/', views.my_complaints, name='my_complaints'),
    path('new/', views.complaint_create, name='create'),
    path('<int:pk>/', views.complaint_detail, name='detail'),
]
