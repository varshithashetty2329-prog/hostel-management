from django.urls import path

from . import views

app_name = 'rooms'

urlpatterns = [
    path('', views.room_list, name='room_list'),
    path('add/', views.room_create, name='room_create'),
    path('<int:pk>/', views.room_detail, name='room_detail'),
    path('<int:pk>/edit/', views.room_edit, name='room_edit'),
    path('allotments/', views.allotment_list, name='allotment_list'),
    path('allotments/add/', views.allotment_create, name='allotment_create'),
    path(
        'allotments/<int:pk>/vacate/',
        views.allotment_vacate,
        name='allotment_vacate',
    ),
    # Resident-only view
    path('my-room/', views.my_room, name='my_room'),
]
