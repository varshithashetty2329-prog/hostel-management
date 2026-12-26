from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.auth_view, name='home'),
    path('login/', views.auth_view, name='login'),
    path('signup/', views.signup_view, name='signup'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/resident/', views.resident_dashboard, name='resident_dashboard'),
    path('dashboard/security/', views.security_dashboard, name='security_dashboard'),
    path('users/', views.user_list, name='user_list'),
    path('users/pending/', views.pending_requests, name='pending_requests'),
    path('users/<int:pk>/approve/', views.approve_request, name='approve_request'),
    path('users/<int:pk>/reject/', views.reject_request, name='reject_request'),
    path('users/add/', views.user_create, name='user_create'),
    path('users/students/add/', views.student_create, name='student_create'),
    path(
        'users/students/credentials/',
        views.student_credentials,
        name='student_credentials',
    ),
    path(
        'users/students/<int:pk>/reset-password/',
        views.student_reset_password,
        name='student_reset_password',
    ),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path(
        'users/<int:pk>/toggle-active/',
        views.user_toggle_active,
        name='user_toggle_active',
    ),
]
