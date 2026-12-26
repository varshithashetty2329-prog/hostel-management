from django.urls import path

from . import views

app_name = 'visitors'

urlpatterns = [
    path('', views.visitor_list, name='visitor_list'),
    path('add/', views.visitor_create, name='create'),
    path('<int:pk>/checkout/', views.visitor_checkout, name='checkout'),
    path('my-visitors/', views.my_visitors, name='my_visitors'),
]
